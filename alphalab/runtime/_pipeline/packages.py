"""Packages: legs traded together, all or none at one instant (ADR-0062).

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Final
from uuid import UUID

from alphalab.allocation.engine import AllocationEngine
from alphalab.allocation.sizing import FixedQuantitySizing
from alphalab.common.append_log import AppendOnlyLog
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.evolve import evolve
from alphalab.common.ids import id_position_after, new_id, use_id_source
from alphalab.common.instant import read_instant
from alphalab.common.order_terms import OrderTerms, TimeInForce
from alphalab.conventions.economics import InstrumentEconomics
from alphalab.core.enums import Side as CoreSide
from alphalab.core.fill import Fill as CoreFill
from alphalab.core.order_request import OrderRequest
from alphalab.core.trade import Trade as CoreTrade
from alphalab.execution.feedback import OrderNews
from alphalab.execution.fill import FillStatus
from alphalab.execution.policy import FillDecision, FillPolicy, FillTiming
from alphalab.execution.report import ExecutionReport
from alphalab.instrument.economics import economics_for
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import Deliverable, OptionTerms
from alphalab.market.events import MarketEvent
from alphalab.oms.engine import OMSEngine
from alphalab.oms.ids import OrderId, order_text
from alphalab.oms.order import Order as OMSOrder
from alphalab.oms.status import OrderType
from alphalab.oms.status import Side as OMSSide
from alphalab.options.enums import OptionType
from alphalab.portfolio.engine import PortfolioEngine
from alphalab.portfolio.exceptions import InsufficientFundsError
from alphalab.portfolio.fx import FxRate, FxRates, MissingRateError, StaleRateError
from alphalab.portfolio.money import to_money
from alphalab.risk.decision import RiskDecision
from alphalab.runtime._pipeline.calendars import _settlement_calendar_refusal
from alphalab.runtime._pipeline.cash import _fx_deal_refusal, _fx_flows, _spendable
from alphalab.runtime._pipeline.common import (
    _MISSED_OPEN,
    _NO_ROUTING,
    _NOT_ORDERS,
    _PACKAGE,
    _PACKAGE_AFTER,
    _PACKAGE_FROM,
    _PACKAGE_LABEL,
    _PACKAGE_LEGS,
    _PACKAGE_LIMIT,
    _PACKAGE_MOST,
    _PACKAGE_UNITS,
    _REST_TURNS,
    _REST_UNTIL,
    _limits_passed,
    _Routed,
    _whose,
)
from alphalab.runtime._pipeline.displayed import _Book, _book_for, _Taken
from alphalab.runtime._pipeline.economics import _economics_of
from alphalab.runtime._pipeline.exchange import _observed, _whole_part
from alphalab.runtime._pipeline.instruments import (
    _declared,
    _fund_record,
    _fx_record,
    _held,
    _strategy_parts,
)
from alphalab.runtime._pipeline.lifecycle import _lifecycle_fill
from alphalab.runtime._pipeline.margin import (
    _borrow_refusal,
    _increases,
    _initial_margin_refusal,
    _margin_standing,
    _package_margin_refusal,
    _venue_blocks,
)
from alphalab.runtime._pipeline.model import (
    ExecutionPipelineState,
    ExecutionRouting,
    PackagesAtVenue,
)
from alphalab.runtime._pipeline.records import (
    _market_price,
    _settlement_refusal,
    _undelivered_refusal,
)
from alphalab.runtime._pipeline.reports import (
    _apply_report_to_portfolio,
    _apply_reports,
    _execute_order,
    _record_venue,
    _submit_and_accept_order,
    _venue_for,
)
from alphalab.runtime._pipeline.resale import _resale_refusal
from alphalab.runtime._pipeline.risk_checks import _risk_decision
from alphalab.runtime._pipeline.routing import _allocate
from alphalab.runtime._pipeline.settlement import _forward_refusal, _terms_refusal
from alphalab.runtime._pipeline.shared import _taken_already
from alphalab.runtime._pipeline.values import (
    _decide_fill,
    _in_budget_currency,
    _settlement_currency_for,
    _whole_units,
)
from alphalab.runtime._pipeline.venue_rules import _locked, _short_sale_refusal, _short_waits
from alphalab.runtime._pipeline.venues import (
    _arrived_at,
    _await_latency,
    _day_order_close,
    _latency_spent,
    _opening,
    _outside_session,
    _ready,
    _rest_over,
)
from alphalab.runtime._pipeline.working import (
    _end_unfilled,
    _expire,
    _fill_taken,
    _levels_executed,
    _offered,
    _unpaid,
)
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.strategy.events import Intent, IntentKind, PackageRefused


@dataclass(frozen=True, slots=True)
class _Component:
    """One deliverable of a package, as one exercise moves it."""

    deliverable: Deliverable
    record: InstrumentRecord
    economics: InstrumentEconomics
    #: Whole units moved, signed: positive taken in by the book.
    units: Decimal
    #: The price per unit it is booked at, its share of the consideration.
    unit_price: Decimal


@dataclass(frozen=True, slots=True)
class _PackagePlan:
    """Everything a package delivery moves, checked before anything does (FUT-016)."""

    components: tuple[_Component, ...]
    #: The deliverables' currency, in which they are booked.
    currency: str
    #: The consideration's currency: the strike and the cash component.
    consideration_currency: str
    #: Converted before the components move: (amount, from, to), or ``None``.
    convert_before: tuple[Decimal, str, str] | None
    #: Converted after: the proceeds back into the consideration's currency.
    convert_after: tuple[Decimal, str, str] | None
    #: The rates both conversions use: the run's, or a quanto contract's fixed one.
    rates: FxRates
    #: Whether the consideration is more than the cash it is paid in, and is
    #: financed: every component taken in declares margin terms (FUT-017).
    financed: bool = False
    #: Whether it is booked as the obligation it leaves: financed, or paid with
    #: cash a pair's line, or margin, owes only later (v4.4, V44-F22).
    owing: bool = False


def _package_plan(
    state: ExecutionPipelineState,
    record: InstrumentRecord,
    terms: OptionTerms,
    economics: InstrumentEconomics,
    closing: Decimal,
    timestamp: float,
    rates: FxRates,
) -> _PackagePlan:
    """Plan a physical delivery of a package -- or refuse it before anything moves (FUT-016).

    The side taking the package in (a call's holder, a put's writer) pays the
    consideration, ``strike x multiplier`` a contract less the cash component it
    receives, in the consideration currency, converted into the deliverables'
    currency at ``timestamp`` by ``rates`` when the two differ. A fraction of a
    unit the book cannot hold is settled in cash in lieu, by the contract's
    declared rule. What is left of the consideration is the whole components'
    cost, apportioned by their observed market values -- the one component's,
    when there is one -- so each is booked through the portfolio's fill
    authority at a price, and the fills move exactly the net cash.
    """

    ctx = ACCOUNTING_CONTEXT
    named = f"{record.symbol} on {record.exchange}"
    direction = Decimal("1") if terms.option_type is OptionType.CALL else Decimal("-1")
    sign = direction if closing > 0 else -direction
    contracts = closing.copy_abs()
    found: list[tuple[Deliverable, InstrumentRecord, InstrumentEconomics, Decimal, Decimal]] = []
    currency: str | None = None
    lieu = Decimal("0")
    for d in terms.deliverables:
        underlying = _declared(state, d.asset_id)
        if underlying is None:
            raise RuntimeValidationError(
                f"{named} delivers {d.asset_id}, which the run's registry does not declare; "
                "nothing can be delivered that the book cannot name."
            )
        if currency is None:
            currency = underlying.currency
        elif underlying.currency != currency:
            raise RuntimeValidationError(
                f"{named} delivers a package priced in {currency} and {underlying.currency}; "
                "one consideration cannot be apportioned across two currencies' components."
            )
        component_economics = economics_for(
            underlying.asset_type,
            underlying.economics,
            f"{underlying.symbol} on {underlying.exchange}",
        )
        if component_economics.value is not None:
            raise RuntimeValidationError(
                f"{named} delivers {underlying.symbol} in a package, and it is worth no multiple "
                "of its price: no part of the consideration can be stated as its price."
            )
        units = ctx.multiply(d.units, contracts)
        whole = _whole_part(state, component_economics, units)
        fraction = ctx.subtract(units, whole)
        if fraction:
            rule = terms.fractions
            if rule is None:
                raise RuntimeValidationError(
                    f"{named} delivers {units} {underlying.symbol}, of which {fraction} is less "
                    "than a unit the book can hold, and declares no cash in lieu for it."
                )
            price = (
                rule.price
                if rule.price is not None
                else _observed(state, d.asset_id, named, "settles a fraction in cash in lieu")
            )
            lieu = ctx.add(
                lieu, ctx.multiply(ctx.multiply(fraction, price), component_economics.multiplier)
            )
        found.append((d, underlying, component_economics, whole, units))
    assert currency is not None  # a package has a deliverable
    consideration_currency = terms.consideration_currency or currency
    units_of_account = state.portfolio.account.currency_units
    net = to_money(
        ctx.subtract(
            ctx.multiply(ctx.multiply(terms.strike, economics.multiplier), contracts),
            ctx.multiply(terms.cash_per_contract, contracts),
        ),
        consideration_currency,
        units_of_account,
    )
    if net <= 0:
        raise RuntimeValidationError(
            f"{named}'s cash component covers its strike: the side taking the package in "
            "would be paid to, which no fill can book."
        )
    conversion_rates = rates
    if terms.consideration_rate is not None and consideration_currency != currency:
        # A quanto contract converts at the rate it fixes, not the market's.
        fixed = FxRate(
            consideration_currency,
            currency,
            terms.consideration_rate,
            timestamp,
            f"{named}'s fixed rate",
        )
        conversion_rates = FxRates.of(
            (
                fixed,
                replace(
                    fixed,
                    base=currency,
                    quote=consideration_currency,
                    rate=ACCOUNTING_CONTEXT.divide(Decimal("1"), terms.consideration_rate),
                ),
            ),
            currency_units=rates.currency_units,
        )
    if consideration_currency == currency:
        net_in_currency = net
    else:
        try:
            net_in_currency = conversion_rates.convert(
                net, consideration_currency, currency, timestamp, units=units_of_account
            ).converted
        except (MissingRateError, StaleRateError) as refused:
            raise RuntimeValidationError(
                f"{named} is paid for in {consideration_currency} and delivers instruments "
                f"priced in {currency}; converting the consideration at {timestamp!r} needs a "
                f"rate the run holds: {refused}"
            ) from refused
    cost = ctx.subtract(net_in_currency, lieu)
    whole_components = [entry for entry in found if entry[3] > 0]
    if not whole_components:
        raise RuntimeValidationError(
            f"{named} would deliver no whole unit of anything; a delivery that is all cash in "
            "lieu is not booked by a fill."
        )
    if cost <= 0:
        raise RuntimeValidationError(
            f"{named}'s cash in lieu ({lieu} {currency}) covers its consideration; the "
            "components' cost would not be positive."
        )
    if len(whole_components) == 1:
        shares = [cost]
    else:
        worth = [
            ctx.multiply(
                ctx.multiply(
                    whole, _observed(state, d.asset_id, named, "apportions its consideration")
                ),
                component_economics.multiplier,
            )
            for d, _, component_economics, whole, _ in whole_components
        ]
        total = sum(worth, Decimal("0"))
        if total <= 0:
            raise RuntimeValidationError(
                f"{named}'s components are observed worth nothing; its consideration cannot be "
                "apportioned by their values."
            )
        shares = [ctx.divide(ctx.multiply(cost, w), total) for w in worth[:-1]]
        shares.append(ctx.subtract(cost, sum(shares, Decimal("0"))))
    components = []
    for (d, underlying, component_economics, whole, _), share in zip(
        whole_components, shares, strict=True
    ):
        unit_price = ctx.divide(share, ctx.multiply(whole, component_economics.multiplier))
        if not component_economics.admits_price(unit_price):
            raise RuntimeValidationError(
                f"{named} would deliver {underlying.symbol} at {unit_price}, which its "
                "economics do not admit."
            )
        moved = ctx.multiply(sign, whole)
        held = _held(state, d.asset_id)
        if (
            moved < 0
            and ctx.add(held, moved) < 0
            and not state.config.allocation_constraints.allow_shorting
        ):
            raise RuntimeValidationError(
                f"{named} must deliver {whole} {underlying.symbol} and the book holds {held}; "
                "the run does not allow a short position, and none is created to make the "
                "delivery."
            )
        components.append(_Component(d, underlying, component_economics, moved, unit_price))
    convert_before = None
    convert_after = None
    paying = sign > 0
    payer_currency = consideration_currency if paying else currency
    owed = net if paying else Decimal("0")
    financed = owing = False
    if paying:
        cash = _spendable(state, consideration_currency, timestamp)
        unmargined = [c.record.symbol for c in components if c.record.margin is None]
        if cash < owed and unmargined:
            raise RuntimeValidationError(
                f"{named} takes delivery for {owed} {payer_currency}, and the book holds "
                f"{cash}; a delivery is financed only when every deliverable declares margin "
                f"terms (InstrumentRecord.margin), and {', '.join(unmargined)} declares none."
            )
        financed = cash < owed
        owing = state.portfolio.cash.available_cash(consideration_currency) < owed
        if consideration_currency != currency:
            convert_before = (net, consideration_currency, currency)
    elif consideration_currency != currency:
        convert_after = (cost, currency, consideration_currency)
    return _PackagePlan(
        tuple(components),
        currency,
        consideration_currency,
        convert_before,
        convert_after,
        conversion_rates,
        financed,
        owing,
    )


def _book_package(
    state: ExecutionPipelineState,
    record: InstrumentRecord,
    plan: _PackagePlan,
    parts: Mapping[str, Decimal],
    timestamp: float,
    rates: FxRates,
    trade_id: str,
) -> ExecutionPipelineState:
    """Move a planned package through the portfolio's fill authority, attributed (FUT-016)."""

    ctx = ACCOUNTING_CONTEXT
    current = state
    if plan.convert_before is not None:
        amount, source, target = plan.convert_before
        portfolio, _ = PortfolioEngine.convert_cash(
            current.portfolio, amount, source, target, plan.rates, timestamp, financed=plan.owing
        )
        current = evolve(current, portfolio=portfolio)
    total = sum(parts.values(), Decimal("0"))
    for component in plan.components:
        asset_id = component.deliverable.asset_id
        shares = tuple(
            (sid, ctx.divide(ctx.multiply(component.units, part), total))
            for sid, part in parts.items()
        )
        component_parts = _strategy_parts(shares, component.units)
        current = _lifecycle_fill(
            current,
            asset_id,
            component.units,
            component.unit_price,
            timestamp,
            component.record.currency,
            component.economics,
            component_parts,
            f"DELIVERY-{trade_id}-{asset_id}",
            financed=plan.owing and component.units > 0,
        )
        budget_value = _in_budget_currency(
            current,
            ctx.multiply(component.unit_price, component.economics.multiplier),
            component.record.currency,
            rates,
            timestamp,
        )
        current = evolve(
            current,
            allocation=AllocationEngine.apply_lifecycle(
                current.allocation, asset_id, {}, asset_id, component_parts, budget_value
            ),
        )
        if asset_id in current.market_prices:
            current = evolve(
                current,
                portfolio=PortfolioEngine.mark_changed(
                    current.portfolio, current.market_prices, timestamp, asset_id
                ),
            )
    if plan.convert_after is not None:
        amount, source, target = plan.convert_after
        portfolio, _ = PortfolioEngine.convert_cash(
            current.portfolio, amount, source, target, plan.rates, timestamp
        )
        current = evolve(current, portfolio=portfolio)
    return current


_ZERO: Final = Decimal("0")

#: The times in force a market package may have: it works until it fills, or
#: its day ends.
_PACKAGE_TIMES: Final = frozenset({TimeInForce.DAY, TimeInForce.GTC})

#: What a package may be: taken as the market is, or at a net price or better (ADR-0110).
_PACKAGE_TYPES: Final = frozenset({OrderType.MARKET, OrderType.LIMIT})


def _packages_requested(
    state: ExecutionPipelineState,
    intents: tuple[Intent, ...],
    timestamp: float,
    *,
    event: MarketEvent | None,
    rest: bool,
    rates: FxRates,
) -> tuple[ExecutionPipelineState, _Routed]:
    """Place each package the batch asks for, whole, or refuse it whole (ADR-0062).

    Packages with the same legs and terms net across strategies into one, but for a buyer and
    a seller at one limit, which is met for one before the other; a package never nets with an
    order for one instrument. Two that come to nothing change hands between the strategies, leg
    by leg (ADR-0133). Each other is allocated as
    its legs, sized ``target * strength * ratio`` whatever the run's sizing
    model, approved by risk as one decision against the book projected with
    every leg, and placed as linked leg orders, worked together at a slice
    close. One that cannot be -- its shape, its prices, its units, allocation or
    risk -- is refused, recorded as a
    :class:`~alphalab.strategy.events.PackageRefused`, and holds nothing. A run
    whose strategies ask for no package takes one test per intent.
    """

    if not any(intent.kind is IntentKind.PACKAGE for intent in intents):
        return state, _NO_ROUTING
    current = state
    groups: dict[tuple[tuple[tuple[str, Decimal], ...], OrderTerms, bool], list[Intent]] = {}
    routed = _NO_ROUTING
    for intent in intents:
        if intent.kind is not IntentKind.PACKAGE:
            continue
        refusal = _package_refusal(current, intent)
        if refusal is not None:
            current, said = _refuse_package(current, intent, timestamp, refusal)
            routed = routed.then(said)
            continue
        legs = tuple(sorted((leg.instrument, leg.ratio) for leg in intent.legs))
        sells = intent.terms.limit_price is not None and intent.target * intent.strength < 0
        groups.setdefault((legs, intent.terms, sells), []).append(intent)
    for group in groups.values():
        current, placed = _place_package(
            current, tuple(group), timestamp, event=event, rest=rest, rates=rates
        )
        routed = routed.then(placed)
    return current, routed


def _package_refusal(state: ExecutionPipelineState, intent: Intent) -> str | None:
    """Why ``intent`` cannot be a package at all, or ``None`` (ADR-0062 section 1)."""

    if intent.terms.algorithm is not None:
        return (
            f"A package's legs trade together at one instant, and {intent.terms.algorithm!r} "
            "works an order over a window."
        )
    if not (state.config.routing.simulates(None) or _goes_to_venue(state)):
        return (
            f"A package's legs are worked together by the simulator, and this run routes "
            f"{state.config.routing.name}."
        )
    if intent.terms.limit_price is not None and _goes_as_legs(state):
        return (
            "A package's limit is a price for all of it, and this run sends its venue each leg as "
            "an order of its own: nothing there would hold them to it together."
        )
    legs = intent.legs
    if len(legs) < 2:
        return f"A package trades two legs or more; this one names {len(legs)}."
    seen: set[str] = set()
    for leg in legs:
        if leg.instrument in seen:
            return f"A package names each leg once; {leg.instrument} appears twice."
        seen.add(leg.instrument)
        if leg.ratio == 0:
            return f"A leg's ratio is not zero; {leg.instrument}'s is."
        if leg.instrument not in state.market_prices:
            return f"Leg {leg.instrument} has no price the run has observed."
    terms = intent.terms
    if terms.order_type not in _PACKAGE_TYPES or terms.time_in_force not in _PACKAGE_TIMES:
        return (
            f"A package is a market or a limit order, good for the day or until cancelled; this "
            f"one is {terms.order_type.name}, {terms.time_in_force.name}."
        )
    if terms.one_of is not None:
        return (
            f"A package's legs trade together or not at all, and are alternatives to nothing; "
            f"this one names {terms.one_of!r}."
        )
    return None


def _goes_to_venue(state: ExecutionPipelineState) -> bool:
    """Whether a package's orders are left for a venue, whole or as its legs (ADR-0138)."""

    config = state.config
    return (
        config.routing is ExecutionRouting.EXTERNAL
        and config.packages_at_venue is not PackagesAtVenue.REFUSED
    )


def _goes_as_legs(state: ExecutionPipelineState) -> bool:
    """Whether each leg of a package is an order of its own at the venue (ADR-0138)."""

    return _goes_to_venue(state) and state.config.packages_at_venue is PackagesAtVenue.AS_LEGS


def _refuse_package(
    state: ExecutionPipelineState,
    intent: Intent,
    timestamp: float,
    reason: str,
    breached: tuple[tuple[str, Decimal, Decimal], ...] = (),
) -> tuple[ExecutionPipelineState, _Routed]:
    """Record that ``intent``'s package was refused whole, in the strategy runtime's log.

    Its strategy is told in ``on_order``, under the package's own label (ADR-0098).
    """

    refused = PackageRefused(
        str(new_id()), timestamp, intent.strategy_id, intent.instrument, reason
    )
    strategy = state.strategy
    said = OrderNews(
        refused.event_id, _whose(intent), reason=reason, refused=intent.instrument,
        breached=breached,
    )  # fmt: skip
    return evolve(
        state, strategy=strategy.evolved(strategy.strategies, (*strategy.events, refused), ())
    ), _Routed(refused=(said,))


def _place_package(
    state: ExecutionPipelineState,
    group: tuple[Intent, ...],
    timestamp: float,
    *,
    event: MarketEvent | None,
    rest: bool,
    rates: FxRates,
) -> tuple[ExecutionPipelineState, _Routed]:
    """Allocate, approve and place one netted package as its legs, or refuse it whole.

    A leg priced in another currency than the budget's or the account's is sized
    and judged at ``rates``, the run's own, as a single order is (v4.4).
    """

    legs = group[0].legs
    net = sum((intent.target * intent.strength for intent in group), Decimal("0"))
    whole = _whole_units(state)
    at_venue, apart = _goes_to_venue(state), _goes_as_legs(state)

    def refuse(
        reason: str, breached: tuple[tuple[str, Decimal, Decimal], ...] = ()
    ) -> tuple[ExecutionPipelineState, _Routed]:
        refused, routed = state, _NO_ROUTING
        for intent in group:
            refused, said = _refuse_package(refused, intent, timestamp, reason, breached)
            routed = routed.then(said)
        return evolve(refused, id_position=id_position_after(refused.id_position)), routed

    if whole and net:
        for leg in legs:
            quantity = net * leg.ratio
            if quantity != quantity.to_integral_value():
                return refuse(
                    f"Leg {leg.instrument} would trade {quantity}, and the run trades whole units."
                )
    terms = group[0].terms
    limit = terms.limit_price
    if limit is not None:
        priced = _priced_legs(state, group[0], timestamp)
        if isinstance(priced, str):
            return refuse(priced)
        terms = priced
    leg_intents = tuple(
        Intent(
            intent.strategy_id,
            leg.instrument,
            intent.target * leg.ratio,
            strength=intent.strength,
            horizon=intent.horizon,
            terms=terms,
            correlation_id=intent.correlation_id,
            timestamp=intent.timestamp,
            metadata=intent.metadata,
            tag=intent.tag,
        )
        for leg in legs
        for intent in group
    )
    allocation, requests, declined = _allocate(
        state, leg_intents, state.market_prices, rates, timestamp, FixedQuantitySizing(),
        divides=False,
    )  # fmt: skip
    if not net:
        why = {
            asked.strategy_id: news.reason
            for news in declined if news.crossed is None for asked in news.contributions
        }  # fmt: skip
        if not why:
            # No order for anything: what the strategies ask for is each other's (ADR-0133).
            return evolve(state, allocation=allocation), _Routed(refused=declined)
        # One may not have its own, so the others have nobody to take theirs from.
        current, routed = state, _NO_ROUTING
        for intent in group:
            if intent.strategy_id in why:
                reason = f"Allocation could not place every leg: {why[intent.strategy_id]}"
                current, refusal = _refuse_package(current, intent, timestamp, reason)
                routed = routed.then(refusal)
        rest_of = tuple(each for each in group if each.strategy_id not in why)
        if rest_of:
            current, placed_alone = _place_package(
                current, rest_of, timestamp, event=event, rest=rest, rates=rates
            )
            routed = routed.then(placed_alone)
        return current, routed
    expected = {leg.instrument: net * leg.ratio for leg in legs}
    placed = {
        request.asset_id: (request.quantity if request.side is CoreSide.BUY else -request.quantity)
        for request in requests
    }
    if placed != expected:
        return refuse(
            "Allocation could not place every leg as the package states: "
            + ", ".join(
                f"{asset} {placed.get(asset, Decimal('0'))} of {quantity}"
                for asset, quantity in expected.items()
            )
            + "."
            + "".join(f" {news.reason}" for news in declined[:1])
        )
    current = evolve(state, allocation=allocation)
    for request in requests:
        if _fund_record(current, request.asset_id) is not None:
            return refuse(
                f"Leg {request.asset_id} is an open-ended fund, dealt once at its NAV, not with a "
                "package's other legs at one instant (ADR-0076)."
            )
        unbookable = _fx_leg_refusal(current, request, timestamp, requests, rates) or _leg_refusal(
            current, request, event, timestamp
        )
        if unbookable is None and apart and _increases(current, request, timestamp):
            # It may be all there is for a time: the account is to carry it alone (ADR-0138).
            unbookable = _initial_margin_refusal(current, request, rates, timestamp)
        if unbookable is not None:
            return refuse(f"Leg {request.asset_id}: {unbookable}")
    if current.config.instruments is not None and any(
        _increases(current, request, timestamp) for request in requests
    ):
        standing = _margin_standing(current, rates, timestamp)
        if standing is not None and standing.equity < standing.maintenance:
            return refuse(
                f"The account is below its maintenance margin -- equity {standing.equity} "
                f"against {standing.maintenance} -- and only what reduces its positions trades "
                "until the call is met."
            )
    requests = _in_settlement_order(current, requests, timestamp)
    routes: list[tuple[str, str] | None] = []
    for request in requests:
        venue = _venue_for(current, request, event, timestamp)
        if isinstance(venue, str):
            return refuse(f"Leg {request.asset_id}: {venue}")
        routes.append(venue)
    decisions: list[RiskDecision] = []
    judged, asked = current, current.risk
    for number, request in enumerate(requests, 1):
        # Approved on the book the legs before it leave: they fill together or not at all
        # (ADR-0106). What the run records of a leg is its judgement on the book as it
        # stands, as it always was, but of one that stands only beside the others.
        beside = requests[number:]
        base = current
        risk, decision = _risk_decision(base, request, timestamp, rates)
        with use_id_source(None):
            _, together = _risk_decision(judged, request, timestamp, rates, beside)
        if not together.approved:
            judge = together if decision.approved else decision
            return refuse(
                f"Risk refused leg {request.asset_id}: {judge.reason}", _limits_passed(judge)
            )
        if not decision.approved:
            if apart:
                return refuse(
                    f"Risk refused leg {request.asset_id} as an order of its own, which this run "
                    f"sends it as: {decision.reason}",
                    _limits_passed(decision),
                )
            base = judged
            risk, decision = _risk_decision(base, request, timestamp, rates, beside)
        said = risk.events[len(base.risk.events) :]
        asked = evolve(
            asked, history=asked.history.append(decision), events=asked.events.extend(said)
        )
        decisions.append(decision)
        judged, unpaid = _as_filled(judged, request, timestamp, rates)
        if unpaid is not None:
            return refuse(f"Leg {request.asset_id}: {unpaid}")
    unmargined = _package_margin_refusal(current, judged, requests, rates, timestamp)
    if unmargined is not None:
        return refuse(unmargined)
    current = evolve(current, risk=asked)
    orders: list[OMSOrder] = []
    for request in requests:
        current, order = _submit_and_accept_order(current, request, timestamp)
        orders.append(order)
    entries = {_PACKAGE_LABEL: group[0].instrument}
    if not apart:
        entries = {
            _PACKAGE: str(orders[0].order_id.value),
            _PACKAGE_LEGS: ",".join(str(order.order_id.value) for order in orders),
            **entries,
        }
    if at_venue and not apart:
        # What its venue is asked for: so many of the package, at its limit (ADR-0138).
        entries[_PACKAGE_UNITS] = str(net)
        if limit is not None:
            entries[_PACKAGE_LIMIT] = str(limit)
    elif not at_venue:
        same = current.config.fill_timing is FillTiming.SAME_EVENT and not rest
        entries[_PACKAGE_FROM if same else _PACKAGE_AFTER] = repr(timestamp)
        if limit is not None:
            entries[_PACKAGE_MOST] = str(ACCOUNTING_CONTEXT.multiply(net, limit))
    for order, venue in zip(orders, routes, strict=True):
        current = evolve(current, oms=OMSEngine.annotate(current.oms, order.order_id, entries))
        if venue is not None:
            current, _ = _record_venue(current, order, venue, timestamp)
        if not at_venue:
            current, _ = _await_latency(
                current, current.oms.orders.find(order.order_id), timestamp, timestamp
            )
    held = tuple(current.oms.orders.find(order.order_id) for order in orders)
    return evolve(current, id_position=id_position_after(current.id_position)), _Routed(
        decisions=tuple(decisions), orders=held
    )


def _priced_legs(state: ExecutionPipelineState, intent: Intent, at: float) -> OrderTerms | str:
    """The terms the legs of a package with a limit are placed on, or why it can have none.

    Market orders: the limit is the package's, and its legs trade together within it or not at
    all. One good for the day ends with the first of its legs' days, by their venues'
    calendars, where it does not say when.
    """

    currencies = sorted({_settlement_currency_for(state, leg.instrument) for leg in intent.legs})
    if len(currencies) > 1:
        return (
            f"Its legs are priced in {', '.join(currencies)}, and a limit is one price: what a "
            "package comes to is not converted to hold it to one."
        )
    terms = replace(intent.terms, order_type=OrderType.MARKET, limit_price=None)
    if (
        terms.time_in_force is not TimeInForce.DAY
        or terms.expire_at is not None
        or _goes_to_venue(state)  # whose day it is
    ):
        return terms
    closes: list[float] = []
    for leg in intent.legs:
        close, unknown = _day_order_close(state, leg.instrument, at)
        if close is None:
            return f"Leg {leg.instrument}: {unknown}"
        closes.append(close)
    return replace(terms, expire_at=min(closes))


def _leg_refusal(
    state: ExecutionPipelineState, request: OrderRequest, event: MarketEvent | None, at: float
) -> str | None:
    """Why one leg could not be an order of its own, or ``None`` (v4.5, ADR-0106).

    What a single order is refused for before it exists, asked of each leg: a short with
    nothing to borrow for it or offered where its venue does not let it be, a sale of units
    still to be delivered or bought too recently, a currency the run does not settle, terms
    the run cannot work. Until v4.5 a package was asked none of it (V45-F40).
    """

    if _increases(state, request, at):
        unborrowable = _borrow_refusal(state, request, at)
        if unborrowable is not None:
            return unborrowable
    unsettled = _settlement_refusal(state, request.asset_id, at)
    if unsettled is not None:
        return unsettled.detail
    return (
        _undelivered_refusal(state, request, at)
        or _short_sale_refusal(state, event, request, at)
        or _resale_refusal(state, request, at)
        or _terms_refusal(state, request, at)
    )


def _as_filled(
    state: ExecutionPipelineState, request: OrderRequest, at: float, rates: FxRates
) -> tuple[ExecutionPipelineState, str | None]:
    """``state`` as ``request`` filled at the market leaves its book, or why it cannot pay.

    What the package's next leg is judged on, and nothing the run keeps: its identifiers are
    of no run. At the market and with no charge, as every order is judged before it fills. A
    book the legs before it have spent refuses the package here, where until v4.5 it stopped
    the run at the fill (V45-F41).
    """

    report = ExecutionReport(
        "", request.order_id, request.asset_id, request.strategy_id, at,
        state.market_prices[request.asset_id], request.quantity, _ZERO, _ZERO, "", "",
        _settlement_currency_for(state, request.asset_id), FillStatus.FULL_FILL,
    )  # fmt: skip
    side = OMSSide.BUY if request.side is CoreSide.BUY else OMSSide.SELL
    with use_id_source(None):
        try:
            return _apply_report_to_portfolio(state, report, side, rates), None
        except InsufficientFundsError as short:
            return state, str(short)


def _fx_leg_refusal(
    state: ExecutionPipelineState,
    request: OrderRequest,
    at: float,
    legs: Sequence[OrderRequest],
    rates: FxRates,
) -> str | None:
    """Why a package's FX leg cannot be booked, or ``None`` (ADR-0067, ADR-0062).

    What a single FX order is refused for before it exists: a pair this run
    cannot trade, a value date it cannot find, a forward its account must value
    and could not (ADR-0084), and a currency that cannot pay the deal by its
    value date, or post what margining it needs (ADR-0085) -- here with the
    package's other legs counted, so a swap's near leg pays its far leg, and a
    roll's two legs offset each other. Any other leg is ``None``.
    """

    fx = _fx_record(state, request.asset_id)
    if fx is None:
        return None
    refused = _settlement_refusal(state, request.asset_id, at)
    if refused is not None:
        return refused.detail
    unvalued = _settlement_calendar_refusal(state, request.asset_id, at)
    if unvalued is not None:
        return unvalued
    unmarkable = _forward_refusal(state, request.asset_id, at, rates)
    if unmarkable is not None:
        return unmarkable
    siblings = tuple(leg for leg in legs if leg is not request)
    return _fx_deal_refusal(state, request, fx, siblings, rates, at)


def _in_settlement_order(
    state: ExecutionPipelineState, requests: Sequence[OrderRequest], at: float
) -> tuple[OrderRequest, ...]:
    """A package's legs in the order they settle: an FX leg at its value date, any other at once.

    A package's legs are booked at its fill in the order it places them, each
    paying from the cash the legs before it left. So a swap's near leg, which
    delivers what its far leg is paid with, is booked first (ADR-0067). A
    package with no FX leg keeps its order: every key is ``at``, and the sort
    is stable.
    """

    def settles(request: OrderRequest) -> float:
        flows = _fx_flows(state, request, at)
        return at if flows is None else flows[2]

    return tuple(sorted(requests, key=settles))


def _packages_working(state: ExecutionPipelineState, assets: Iterable[str]) -> bool:
    """Whether a package has a leg working in one of ``assets`` (ADR-0062).

    None that a venue works: what it fills of one is the venue's to say.
    """

    if not state.config.routing.simulates(None):
        return False
    oms = state.oms
    return any(
        _PACKAGE in oms.orders.find(order_id).metadata
        for asset_id in assets
        for order_id in oms.working_orders_for(asset_id)
    )


def _work_packages(
    state: ExecutionPipelineState,
    at: float,
    assets: tuple[str, ...],
    policy: FillPolicy,
    rates: FxRates,
) -> tuple[ExecutionPipelineState, _Routed]:
    """Each package working in the instant's assets, at its close: all legs or none (ADR-0062)."""

    current = state
    routed = _NO_ROUTING
    seen: set[str] = set()
    for asset_id in assets:
        for order_id in tuple(current.oms.working_orders_for(asset_id)):
            order = current.oms.orders.find(order_id)
            package = order.metadata.get(_PACKAGE)
            if package is None or package in seen:
                continue
            seen.add(package)
            legs = tuple(
                current.oms.orders.find(OrderId(UUID(leg)))
                for leg in order.metadata[_PACKAGE_LEGS].split(",")
            )
            current, turned = _package_turn(current, legs, at, assets, policy, rates)
            routed = routed.then(turned)
    return evolve(current, id_position=id_position_after(current.id_position)), routed


def _package_turn(
    state: ExecutionPipelineState,
    legs: tuple[OMSOrder, ...],
    at: float,
    assets: tuple[str, ...],
    policy: FillPolicy,
    rates: FxRates,
) -> tuple[ExecutionPipelineState, _Routed]:
    """One package's turn at the close of instant ``at``."""

    current = state
    if not all(leg.is_open for leg in legs):
        # A leg ended otherwise -- an expiry, a settlement, a split -- and the
        # package ends with it: its legs become terminal together.
        for leg in legs:
            if leg.is_open:
                current = _end_unfilled(current, leg, at)
        return current, _Routed(orders=tuple(current.oms.orders.find(leg.order_id) for leg in legs))
    if any(leg.expire_at is not None and at >= leg.expire_at for leg in legs):
        # Its day ended unfilled: every leg expires with it, as a day order does.
        for leg in legs:
            current = _expire(current, leg, at)
        return current, _Routed(orders=tuple(current.oms.orders.find(leg.order_id) for leg in legs))
    first = legs[0]
    after, from_ = first.metadata.get(_PACKAGE_AFTER), first.metadata.get(_PACKAGE_FROM)
    if (after is not None and at <= read_instant(after)) or (
        from_ is not None and at < read_instant(from_)
    ):
        return current, _NO_ROUTING
    if any(leg.asset_id not in assets or not _ready(leg, at) for leg in legs):
        return current, _NO_ROUTING  # an instant that prices every leg, after its latency
    if _rest_over(first, at):
        return _end_package(current, legs, at)
    events = _instant_events(current.market.events, at)
    if any(_outside_session(current, events[leg.asset_id], leg.asset_id) for leg in legs):
        # A pre- or post-market bar gives no NEXT_OPEN order its turn (ADR-0060
        # section 2), and a leg without one keeps its package waiting (V44-F28).
        return current, _NO_ROUTING
    decided: list[tuple[OMSOrder, MarketEvent, Decimal, FillDecision]] = []
    books: dict[str, tuple[_Book, _Taken]] = {}
    for leg in legs:
        leg_event = events[leg.asset_id]
        # A bar that opened before the package was decided prices it at its close.
        missed = leg.metadata.get(_MISSED_OPEN) == leg_event.event_id
        opened = None if missed else _opening(current, leg, leg_event)
        price = current.market_prices[leg.asset_id] if opened is None else opened
        asked, book = policy, None
        if current.execution.walked is not None:
            asked, book = _book_for(current, None, leg.asset_id, policy)
        # A displayed price has someone at it; the one price an event gives, at a locked
        # limit, does not (ADR-0105) -- unless the leg was there while the bar traded inside.
        shown = book is not None and opened is None
        there = None if missed or _arrived_at(leg) >= at else leg_event
        if (
            _venue_blocks(current, leg.asset_id, at, price)
            or (not shown and _locked(current, leg.asset_id, leg.side, at, price, there))
            or _short_waits(current, leg, at)
        ):
            return current, _NO_ROUTING  # a block on any leg blocks the package: it rests
        if book is None or opened is not None:
            taken_already = _taken_already(current, leg.asset_id, leg.side, leg_event)
            decision = _decide_fill(
                asked, leg, leg_event, price, _whole_units(current), taken=taken_already
            )
        elif not book.stands:
            return current, _NO_ROUTING  # no displayed book to take from: the package waits
        else:
            decision, taken = _offered(current, leg, at, asked, book)
            books[leg.asset_id] = book, taken
        decided.append((leg, leg_event, price, decision))
    most = first.metadata.get(_PACKAGE_MOST)
    if not all(
        decision.status is FillStatus.FULL_FILL
        and (decision.quantity is None or decision.quantity >= leg.remaining_quantity)
        for leg, _, _, decision in decided
    ):
        if most is not None:
            return current, _NO_ROUTING  # one with a limit rests, as an order with one does
        return _package_unfilled(current, legs, at)
    if most is not None and _comes_to(current, [each[:3] for each in decided], books, at) > Decimal(
        most
    ):
        return current, _NO_ROUTING  # past its limit: it rests
    reports: list[ExecutionReport] = []
    fills: list[CoreFill] = []
    trades: list[CoreTrade] = []
    unfilled = current
    try:
        for leg, leg_event, price, _ in decided:
            walked = books.get(leg.asset_id)
            if walked is None:
                whole = FillDecision(FillStatus.FULL_FILL, leg.remaining_quantity)
                stamped = _latency_spent(current)
                current, new_reports = _execute_order(
                    current, leg, whole, leg_event, price=price, stamped_at_event=stamped
                )
                current, new_fills, new_trades = _apply_reports(current, leg, new_reports, rates)
            else:
                current, new_reports, new_fills, new_trades = _fill_taken(
                    current, leg, at, *walked, rates
                )
            reports.extend(new_reports)
            fills.extend(new_fills)
            trades.extend(new_trades)
    except InsufficientFundsError as short:
        # One leg the account cannot pay for is a package it cannot: none of it filled (ADR-0118).
        current = unfilled
        for leg in legs:
            current = _unpaid(current, current.oms.orders.find(leg.order_id), at, short)
        return current, _Routed(orders=tuple(current.oms.orders.find(leg.order_id) for leg in legs))
    return current, _Routed(
        orders=tuple(current.oms.orders.find(leg.order_id) for leg in legs),
        reports=tuple(reports),
        fills=tuple(fills),
        trades=tuple(trades),
    )


def _comes_to(
    state: ExecutionPipelineState,
    legs: Sequence[tuple[OMSOrder, MarketEvent, Decimal]],
    books: Mapping[str, tuple[_Book, _Taken]],
    at: float,
) -> Decimal:
    """What the package's legs would cost in all, filled now: what is paid less what is received.

    At the prices they would fill at, the run's spread, slippage and impact in them as in any
    order's held to its limit, and its commission not. Each unit is worth what its economics
    say, multiplier included. Nothing is booked, and no identifier of the run's is drawn.
    """

    ctx = ACCOUNTING_CONTEXT
    total = _ZERO
    with use_id_source(None):
        for leg, event, price in legs:
            walked = books.get(leg.asset_id)
            if walked is None:
                whole = FillDecision(FillStatus.FULL_FILL, leg.remaining_quantity)
                _, reports = _execute_order(state, leg, whole, event, price=price)
            else:
                _, reports = _levels_executed(state, leg, at, *walked)
            economics = _economics_of(state, leg.asset_id)
            for report in reports:
                unit = report.fill_price
                if economics is not None:
                    unit = economics.worth(unit)
                paid = ctx.multiply(report.fill_quantity, unit)
                total = ctx.add(total, paid if leg.side is OMSSide.BUY else ctx.minus(paid))
    return total


def _package_unfilled(
    state: ExecutionPipelineState, legs: tuple[OMSOrder, ...], at: float
) -> tuple[ExecutionPipelineState, _Routed]:
    """A turn at which not every leg would fill in full: none fills (ADR-0062 section 5).

    Withdrawn after it, every leg together, unless the run declares a resting
    remainder (ADR-0060), when the package keeps its turns until its rest ends.
    """

    rest = state.config.remainder
    if rest is None:
        return _end_package(state, legs, at)
    current = state
    first = legs[0]
    if rest.events is not None:
        held = first.metadata.get(_REST_TURNS)
        if held is None:
            entries = {_REST_TURNS: str(rest.events)}  # its rest begins: that many more turns
        else:
            left = int(held) - 1
            if left <= 0:
                return _end_package(current, legs, at)
            entries = {_REST_TURNS: str(left)}
    else:
        if _REST_UNTIL in first.metadata:
            return current, _NO_ROUTING
        assert rest.seconds is not None
        entries = {_REST_UNTIL: repr(at + rest.seconds)}
    for leg in legs:
        current = evolve(current, oms=OMSEngine.annotate(current.oms, leg.order_id, entries))
    return current, _NO_ROUTING


def _end_package(
    state: ExecutionPipelineState, legs: tuple[OMSOrder, ...], at: float
) -> tuple[ExecutionPipelineState, _Routed]:
    """Withdraw every leg of a package that did not fill, and free what each held."""

    current = state
    for leg in legs:
        current = _end_unfilled(current, current.oms.orders.find(leg.order_id), at)
    return current, _Routed(orders=tuple(current.oms.orders.find(leg.order_id) for leg in legs))


def _packages_labelled(
    state: ExecutionPipelineState, label: str, strategy_id: str, named: str | None
) -> tuple[tuple[OMSOrder, ...], ...]:
    """The open legs of each package working under ``label`` that ``strategy_id`` has a part in.

    In the order they were placed; of them only the one ``named`` by its id, when one is.
    """

    found: dict[str, list[OMSOrder]] = {}
    for order_id in state.oms.active_orders:
        order = state.oms.orders.find(order_id)
        package = order.metadata.get(_PACKAGE)
        if package is None or order.metadata.get(_PACKAGE_LABEL) != label:
            continue
        if named is not None and package != named:
            continue
        parts = AllocationEngine.contributions_for(state.allocation, order_text(order_id))
        if any(part.strategy_id == strategy_id for part in parts):
            found.setdefault(package, []).append(order)
    return tuple(tuple(legs) for legs in found.values())


def _instant_events(events: AppendOnlyLog[MarketEvent], at: float) -> dict[str, MarketEvent]:
    """Each asset's last event at instant ``at``, read back from the newest by index."""

    found: dict[str, MarketEvent] = {}
    index = len(events) - 1
    while index >= 0 and events[index].timestamp == at:
        priced = _market_price(events[index])
        if priced is not None and priced[0] not in found:
            found[priced[0]] = events[index]
        index -= 1
    return found


def _for_orders(intents: tuple[Intent, ...]) -> tuple[Intent, ...]:
    """The intents allocation sizes into orders: every one but an exercise instruction (FUT-014)."""

    # any() over the intents, in order, without a generator (v4.3, WS-15, TD-144).
    for intent in intents:
        if intent.kind in _NOT_ORDERS:
            break
    else:
        return intents
    return tuple(intent for intent in intents if intent.kind not in _NOT_ORDERS)
