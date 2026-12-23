"""Margin, borrow and the checks an order meets before it is routed.

What an order or a book needs in margin and buying power; what a short sale
draws and a locate allows; a venue's price bands, ticks and blocks; and the
targets and charges a buy-in sets.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace
from decimal import Decimal

from alphalab.allocation.engine import AllocationEngine
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.evolve import evolve
from alphalab.conventions.tick import RoundingDirection, is_on_tick, round_to_tick
from alphalab.core.contribution import split_by_contribution
from alphalab.core.enums import Side as CoreSide
from alphalab.core.order_request import OrderRequest
from alphalab.execution.report import ExecutionReport
from alphalab.instrument.borrow import BorrowAvailability
from alphalab.instrument.controls import BandAction, KnownControls, TradingControls
from alphalab.instrument.margin import (
    MarginBasis,
    MarginTerms,
    OptionRisk,
    ScenarioMargin,
    read_surface,
)
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import OptionTerms
from alphalab.oms.order import Order as OMSOrder
from alphalab.oms.status import Side as OMSSide
from alphalab.portfolio.corporate_actions import CashFlow, CashFlowKind
from alphalab.portfolio.engine import PortfolioEngine, PortfolioState
from alphalab.portfolio.fx import FxRates
from alphalab.portfolio.fx_margin import converted, value_under
from alphalab.portfolio.money import to_money
from alphalab.portfolio.nav import NAVCalculator
from alphalab.portfolio.settlement import _indexed
from alphalab.risk.surfaces import select
from alphalab.runtime._pipeline.common import _ATTRIBUTION_QUANTUM, BUY_IN
from alphalab.runtime._pipeline.economics import _economics_of, _unit_value, _working_shares
from alphalab.runtime._pipeline.fx_margin import _margined_forward, _raises_exposure
from alphalab.runtime._pipeline.instruments import _declared, _fx_record
from alphalab.runtime._pipeline.model import ExecutionPipelineState, MarginHolding, MarginPosition
from alphalab.runtime._pipeline.values import _price_in_base, _whole_units
from alphalab.strategy.events import Intent, IntentKind


def margin_position(
    state: ExecutionPipelineState, rates: FxRates, as_of: float
) -> MarginPosition | None:
    """The account's margin at ``as_of``, or ``None`` when no position held declares margin.

    Each position whose instrument declares :class:`~alphalab.instrument.margin.MarginTerms`
    requires its initial and maintenance amounts on its own -- a rate of its
    absolute market value, or an amount per contract -- converted into the base
    currency by ``rates`` at ``as_of``. Margin equity is the book's net asset
    value less each long, fully paid position's haircut on its market value, and
    without the FX forwards dealt on margin and what is posted against them:
    those are between the account and their dealers (v4.4, ADR-0085). A
    book holding no margined position has no margin; only the instruments the
    registry's index says declare margin are read, so a run declaring none
    costs one emptiness check (FUT-017).
    """

    registry = state.config.instruments
    if registry is None or not registry.margined:
        return None
    portfolio = state.portfolio
    base = portfolio.account.base_currency
    units = portfolio.account.currency_units
    ctx = ACCOUNTING_CONTEXT

    def in_base(amount: Decimal, currency: str) -> Decimal:
        if currency == base or not amount:
            return amount
        return rates.convert(amount, currency, base, as_of, units=units).converted

    model = registry.margin_model
    repriced = model.repriced if isinstance(model, ScenarioMargin) else None
    holdings: list[MarginHolding] = []
    haircuts = Decimal("0")
    # Only what the registry's index says declares margin is read: a book's other
    # positions cost nothing, however many there are.
    for asset_id in registry.margined:
        position = portfolio.positions.get(asset_id)
        record = _declared(state, asset_id)
        terms = None if record is None else record.margin
        if position is None or terms is None or position.quantity == 0:
            continue
        value = in_base(
            ctx.multiply(
                ctx.multiply(position.quantity.copy_abs(), position.market_price),
                position.multiplier,
            ),
            position.currency,
        )
        unit_value = ctx.divide(value, position.quantity.copy_abs())
        if terms.basis is MarginBasis.VALUE_RATE:
            initial = terms.requirement(position.quantity, value, initial=True)
            maintenance = terms.requirement(position.quantity, value, initial=False)
            unit_initial = ctx.multiply(unit_value, terms.initial)
        else:
            initial = in_base(terms.requirement(position.quantity, value, True), position.currency)
            maintenance = in_base(
                terms.requirement(position.quantity, value, False), position.currency
            )
            unit_initial = in_base(terms.initial, position.currency)
        unit_maintenance = (
            ctx.multiply(unit_value, terms.maintenance)
            if terms.basis is MarginBasis.VALUE_RATE
            else in_base(terms.maintenance, position.currency)
        )
        haircut_rate = terms.haircut if position.pays_notional else Decimal("0")
        option = (
            _option_risk(state, record, position.currency, in_base, as_of)
            if repriced and asset_id in repriced
            else None
        )
        collateral = Decimal("0")
        if position.quantity > 0 and position.pays_notional and terms.haircut:
            haircuts += ctx.multiply(value, terms.haircut)
            collateral = ctx.multiply(unit_value, terms.haircut)
        holdings.append(
            MarginHolding(
                asset_id,
                position.quantity,
                terms,
                initial,
                maintenance,
                unit_initial,
                collateral,
                unit_value,
                unit_maintenance,
                haircut_rate,
                option,
            )
        )
    if not holdings:
        return None
    if portfolio.unsettled and _indexed(portfolio.unsettled).delivers:
        # Units an exchange owes and has not delivered are the holder's, and
        # valued, but not collateral unless their convention says (FUT-037).
        for entry in portfolio.unsettled:
            if (
                entry.delivery is None
                or not entry.pending_at(as_of)
                or "collateral" in entry.delivery.split(",")
            ):
                continue
            owed = portfolio.positions.get(entry.asset_id)
            if owed is None or entry.quantity <= 0:
                continue
            haircuts += in_base(
                ctx.multiply(ctx.multiply(entry.quantity, owed.market_price), owed.multiplier),
                owed.currency,
            )
    nav = _own_equity(portfolio, rates, as_of)
    holdings.sort(key=lambda h: (h.terms.priority, -h.initial, h.asset_id))
    if model is None:
        initial_total = sum((h.initial for h in holdings), Decimal("0"))
        maintenance_total = sum((h.maintenance for h in holdings), Decimal("0"))
    else:
        # The account's declared model reads every margined position at once
        # (FUT-019); each holding keeps its own figures for liquidation order.
        required = model.requirement(tuple(h.exposure() for h in holdings))
        initial_total, maintenance_total = required.initial, required.maintenance
    return MarginPosition(
        equity=ctx.subtract(nav, haircuts),
        initial=initial_total,
        maintenance=maintenance_total,
        holdings=tuple(holdings),
        model=model,
    )


def _option_risk(
    state: ExecutionPipelineState,
    record: InstrumentRecord | None,
    currency: str,
    in_base: Callable[[Decimal, str], Decimal],
    as_of: float,
) -> OptionRisk | None:
    """A repriced option's facts at ``as_of``, ``units`` per contract, or ``None`` (FUT-026).

    Its terms in effect now and its underlying's price now. Until the run has
    priced the underlying there is nothing to value the option from, and it is
    margined by its own terms, offsetting nothing -- never at a guessed price.
    """

    terms = None if record is None else record.terms
    assert record is not None and isinstance(terms, OptionTerms)
    effective = terms.effective(as_of)
    underlying = effective.deliverable.asset_id
    price = state.market_prices.get(underlying)
    if price is None:
        return None
    return OptionRisk(
        underlying,
        price,
        effective.strike,
        effective.option_type,
        effective.exercise_style,
        effective.expires_at,
        as_of,
        effective.deliverable.units,
        in_base(Decimal("1"), currency),
        _observed_volatility(state, underlying, effective.strike, effective.expires_at, as_of),
    )


def _observed_volatility(
    state: ExecutionPipelineState,
    underlying: str,
    strike: Decimal,
    expires_at: float,
    as_of: float,
) -> Decimal | None:
    """The volatility the surfaces delivered so far give an option, or ``None`` (FUT-039).

    Read only when the account's model reads a feed: of the feed's surfaces for
    the underlying known by ``as_of``, :func:`~alphalab.risk.surfaces.select`'s
    choice, at the option's strike and expiry; ``None`` where none is known, it
    is older than the model allows, or it quotes nothing there.
    """

    registry = state.config.instruments
    model = None if registry is None else registry.margin_model
    if not isinstance(model, ScenarioMargin) or model.surface_feed is None:
        return None
    feed = model.surface_feed
    chosen = select(
        (o for o in state.risk.surfaces.get(underlying, ()) if o.source == feed),
        as_of,
        model.surface_max_age,
    )
    if chosen is None:
        return None
    return read_surface(chosen.surface, strike, expires_at)


def _own_equity(portfolio: PortfolioState, rates: FxRates, as_of: float) -> Decimal:
    """Net asset value, without the FX forwards on margin and what is posted for them (ADR-0085)."""

    base = portfolio.account.base_currency
    equity = NAVCalculator.of(portfolio, base, rates, as_of)
    for agreement in portfolio.account.agreements:
        dealt = value_under(portfolio, agreement, base, rates, as_of)
        posted = converted(
            portfolio.cash.posted.get(agreement.dealer, Decimal("0")),
            agreement.currency,
            base,
            rates,
            as_of,
        )
        elsewhere = ACCOUNTING_CONTEXT.add(dealt, posted)
        equity = ACCOUNTING_CONTEXT.subtract(
            equity, to_money(elsewhere, base, portfolio.account.currency_units)
        )
    return equity


def _increases(state: ExecutionPipelineState, request: OrderRequest, at: float) -> bool:
    """Whether ``request`` would open a position, increase one's size, or reverse it.

    A forward on margin holds no position: it is read by what its agreement's
    deals net to (v4.4, ADR-0085).
    """

    covered = _margined_forward(state, request.asset_id)
    if covered is not None:
        return _raises_exposure(state, covered, _signed(request), at)
    return _growth_of(state, request.asset_id, _signed(request)) > 0


def _signed(request: OrderRequest) -> Decimal:
    return request.quantity if request.side is CoreSide.BUY else -request.quantity


def _growth_of(state: ExecutionPipelineState, asset_id: str, signed: Decimal) -> Decimal:
    """Units of new exposure ``signed`` adds to the filled position: as the risk gate counts."""

    position = state.portfolio.positions.get(asset_id)
    held = Decimal("0") if position is None else position.quantity
    after = ACCOUNTING_CONTEXT.add(held, signed)
    if (held > 0 > after) or (held < 0 < after):
        return after.copy_abs()
    return max(Decimal("0"), ACCOUNTING_CONTEXT.subtract(after.copy_abs(), held.copy_abs()))


def _unit_margin(
    state: ExecutionPipelineState,
    asset_id: str,
    terms: MarginTerms,
    unit_value: Decimal,
    rates: FxRates,
    at: float,
) -> Decimal:
    """What one unit of ``asset_id`` requires at the initial rate, in the base currency.

    ``unit_value`` is one unit's value in the base currency, multiplier included.
    """

    if terms.basis is MarginBasis.VALUE_RATE:
        return ACCOUNTING_CONTEXT.multiply(unit_value.copy_abs(), terms.initial)
    record = _declared(state, asset_id)
    currency = state.portfolio.account.base_currency if record is None else record.currency
    base = state.portfolio.account.base_currency
    if currency == base:
        return terms.initial
    units = state.portfolio.account.currency_units
    return rates.convert(terms.initial, currency, base, at, units=units).converted


def _buying_power_charge(
    state: ExecutionPipelineState,
    asset_id: str,
    unit_value: Decimal,
    rates: FxRates,
    at: float,
    buying: bool = False,
) -> Decimal | None:
    """What a unit of growth in ``asset_id`` spends of buying power, when not its value (FUT-017).

    An instrument that pays no notional -- a future settled by variation --
    moves no cash when it trades: what opening it commits is the initial margin
    its record declares, not the notional, which the gate charged until v4.2.0.
    A fully paid instrument whose terms allow a purchase on margin
    (``MarginTerms.purchase_on_margin``, FUT-018) spends its initial requirement
    when ``buying``: what the cash does not cover is financed. ``None`` --
    charge the notional, as always -- otherwise: a short sale, a fully paid
    purchase, an instrument declaring no margin terms; a registry declaring none
    costs one emptiness check.

    An FX deal (ADR-0067) spends none, on either side: it opens no position, and
    what it pays is one currency's cash by its value date, which
    :func:`_fx_cash_refusal` holds it to -- with the credits that arrive by then,
    which a base-currency sum of the book's cash cannot see.
    """

    if _fx_record(state, asset_id) is not None:
        return Decimal("0")
    registry = state.config.instruments
    if registry is None or not registry.margined or asset_id not in registry.margined:
        return None
    record = _declared(state, asset_id)
    if record is None or record.margin is None:
        return None
    economics = _economics_of(state, asset_id)
    pays = economics is None or economics.settlement.pays_notional
    if pays and not (buying and record.margin.purchase_on_margin):
        return None
    if registry.margin_model is not None:
        # Under a declared margin model what such an order commits is the
        # model's to say, and the model's own checks gate it -- the pre-trade
        # initial requirement and the risk gate's margin figure -- so its own
        # requirement is not charged again here, offset-blind (FUT-019).
        return Decimal("0")
    return _unit_margin(state, asset_id, record.margin, unit_value, rates, at)


def _borrow_refusal(state: ExecutionPipelineState, request: OrderRequest, at: float) -> str | None:
    """Why ``request`` cannot be borrowed for, or ``None`` (FUT-018).

    Read only for an order that would grow a short in an instrument declaring
    borrow terms: the book's short after it -- filled, every working order in
    the instrument and this one -- must be within what the entry in effect at
    ``at`` makes available. Before the first entry nothing is available.
    """

    record = _declared(state, request.asset_id)
    if record is None or record.borrow is None:
        return None
    terms = record.borrow
    position = state.portfolio.positions.get(request.asset_id)
    committed = Decimal("0") if position is None else position.quantity
    for order_id in state.oms.working_orders_for(request.asset_id):
        order = state.oms.orders.find(order_id)
        remaining = order.remaining_quantity
        committed = ACCOUNTING_CONTEXT.add(
            committed, remaining if order.side is OMSSide.BUY else -remaining
        )
    after = ACCOUNTING_CONTEXT.add(committed, _signed(request))
    if after >= 0 or (after.copy_abs() <= committed.copy_abs() and committed < 0):
        return None
    entry = terms.in_effect(at)
    if entry is None:
        return (
            f"No borrow is in effect for {record.symbol} at {at!r} (its borrow terms start "
            f"at {terms.entries[0].effective_at!r}); nothing can be sold short."
        )
    if entry.available is not None and after.copy_abs() > entry.available:
        return (
            f"Selling short would leave the book short {after.copy_abs()} {record.symbol}, "
            f"and {entry.available} is available to borrow at {at!r}."
        )
    if entry.allocations:
        return _located_refusal(state, request, entry, record.symbol, at)
    return None


def _strategy_shorts(state: ExecutionPipelineState, asset_id: str) -> dict[str, Decimal]:
    """Each strategy's own holding of ``asset_id``: its share, and its share of what is working."""

    held = dict(AllocationEngine.shares_of(state.allocation, asset_id))
    for order_id in state.oms.working_orders_for(asset_id):
        order = state.oms.orders.find(order_id)
        contributions = state.allocation.contributions.get(str(order_id.value), ())
        signed = (
            order.remaining_quantity if order.side is OMSSide.BUY else -order.remaining_quantity
        )
        for strategy_id, part in split_by_contribution(signed, contributions, _ATTRIBUTION_QUANTUM):
            held[strategy_id] = ACCOUNTING_CONTEXT.add(held.get(strategy_id, Decimal("0")), part)
    return held


def _drawn(held: Mapping[str, Decimal], entry: BorrowAvailability) -> Decimal:
    """What the strategies short beyond their own allocations draw on the shared borrow."""

    return sum(
        (max(Decimal("0"), -h - entry.allocated(sid)) for sid, h in held.items() if h < 0),
        Decimal("0"),
    )


def _located_refusal(
    state: ExecutionPipelineState,
    request: OrderRequest,
    entry: BorrowAvailability,
    symbol: str,
    at: float,
) -> str | None:
    """Why a strategy's short would draw more than the shared borrow left, or ``None`` (FUT-035).

    Borrow located per strategy: each may be short its own allocation, and
    beyond it draws on what the lender left shared -- first come, so a short
    already held keeps its draw, and a unit is never claimed twice.
    """

    held = _strategy_shorts(state, request.asset_id)
    before = _drawn(held, entry)
    for contribution in request.contributions:
        held[contribution.strategy_id] = ACCOUNTING_CONTEXT.add(
            held.get(contribution.strategy_id, Decimal("0")), contribution.quantity
        )
    after = _drawn(held, entry)
    shared = entry.shared
    assert shared is not None  # allocations are of a stated availability
    if after <= before or after <= shared:
        return None
    growing = sorted(c.strategy_id for c in request.contributions if c.quantity < 0)
    return (
        f"Selling short would leave {', '.join(growing)} short beyond the {symbol} located for "
        f"it at {at!r}, drawing {after} on the {shared} the lender shares between strategies."
    )


def _initial_margin_refusal(
    state: ExecutionPipelineState, request: OrderRequest, rates: FxRates, at: float
) -> str | None:
    """Why ``request`` would leave equity below the initial requirement, or ``None`` (FUT-017).

    Read only for an order growing a position in an instrument that declares
    margin terms. The requirement counts the margined positions held, every
    working order growing one, and this order's growth, each at its current
    price; equity is the account's margin equity, less the haircut a long,
    fully paid purchase adds to it.
    """

    registry = state.config.instruments
    if registry is None or not registry.margined or request.asset_id not in registry.margined:
        return None
    record = _declared(state, request.asset_id)
    if record is None or record.margin is None:
        return None
    if registry.margin_model is not None:
        projected = _projected_margin(state, request, rates, at)
        if projected is None or projected[0] >= projected[1]:
            return None
        return (
            f"The order would leave the account below its initial margin -- equity "
            f"{projected[0]} against {projected[1]} required under the account's margin model "
            "-- and an order growing a margined position trades only within it."
        )
    ctx = ACCOUNTING_CONTEXT
    margin = margin_position(state, rates, at)
    if margin is None:
        equity = _own_equity(state.portfolio, rates, at)
        initial = Decimal("0")
    else:
        equity, initial = margin.equity, margin.initial

    def unit_value(asset_id: str) -> Decimal | None:
        price = state.market_prices.get(asset_id)
        if price is None:
            return None
        return _unit_value(
            state, asset_id, _price_in_base(state, asset_id, price, rates, at)
        ).copy_abs()

    committed = Decimal("0")
    for asset_id in registry.margined:
        margined = _declared(state, asset_id)
        terms = None if margined is None else margined.margin
        value = unit_value(asset_id)
        if terms is None or value is None:
            continue
        for order_id in state.oms.working_orders_for(asset_id):
            order = state.oms.orders.find(order_id)
            remaining = order.remaining_quantity
            growth = _growth_of(
                state, asset_id, remaining if order.side is OMSSide.BUY else -remaining
            )
            if growth:
                committed = ctx.add(
                    committed,
                    ctx.multiply(growth, _unit_margin(state, asset_id, terms, value, rates, at)),
                )
    value = unit_value(request.asset_id)
    if value is None:
        return None  # refused as unpriced, after this
    growth = _growth_of(state, request.asset_id, _signed(request))
    added = ctx.multiply(
        growth, _unit_margin(state, request.asset_id, record.margin, value, rates, at)
    )
    economics = _economics_of(state, request.asset_id)
    pays = economics is None or economics.settlement.pays_notional
    held = state.portfolio.positions.get(request.asset_id)
    after_long = request.side is CoreSide.BUY and (held is None or held.quantity >= 0)
    if pays and after_long and record.margin.haircut:
        equity = ctx.subtract(
            equity, ctx.multiply(ctx.multiply(growth, value), record.margin.haircut)
        )
    required = ctx.add(ctx.add(initial, committed), added)
    if equity >= required:
        return None
    return (
        f"The order would leave the account below its initial margin -- equity {equity} "
        f"against {required} required, {added} of it this order's -- and an order growing a "
        "margined position trades only within it."
    )


def _forced_target(
    state: ExecutionPipelineState, strategy_id: str, asset_id: str, share: Decimal, trade: Decimal
) -> Decimal:
    """The target that makes allocation trade exactly ``trade`` for a forced reduction.

    A liquidation and a buy-in move what the account requires, whatever the
    strategy has resting: allocation measures a target against the position and
    the strategy's working orders, so the target names both, and the order is
    ``trade`` -- never absorbed by a resting order, and never read through the
    run's sizing model, as a delta would be (ACC-016).
    """

    probe = Intent(strategy_id, asset_id, Decimal("0"), kind=IntentKind.TARGET_QUANTITY)
    working = _working_shares(state, (probe,)).get((strategy_id, asset_id), Decimal("0"))
    return ACCOUNTING_CONTEXT.add(ACCOUNTING_CONTEXT.add(share, working), trade)


def _buy_in_charges(
    state: ExecutionPipelineState, order: OMSOrder, report: ExecutionReport
) -> ExecutionPipelineState:
    """The lender's premium on one fill of a buy-in, and its fee on the first (FUT-035).

    By the borrow entry in effect at the buy-in's instant, in the instrument's
    currency, as ``FEE`` cash flows -- one for each strategy the cover was
    placed for, in proportion to its part, the reference naming it.
    """

    record = _declared(state, order.asset_id)
    assert record is not None and record.borrow is not None
    entry = record.borrow.in_effect(float(order.metadata[BUY_IN]))
    if entry is None:
        return state
    ctx = ACCOUNTING_CONTEXT
    value = _unit_value(
        state, order.asset_id, ctx.multiply(report.fill_quantity, report.fill_price)
    ).copy_abs()
    charge = Decimal("0")
    if entry.buy_in_premium is not None:
        charge = ctx.add(charge, ctx.multiply(value, entry.buy_in_premium))
    if entry.buy_in_fee is not None and order.filled_quantity == 0:
        charge = ctx.add(charge, entry.buy_in_fee)
    if charge == 0:
        return state
    contributions = state.allocation.contributions.get(str(order.order_id.value), ())
    parts = split_by_contribution(charge, contributions, Decimal("0.01")) or (
        (order.strategy_id, charge),
    )
    portfolio = state.portfolio
    for strategy_id, part in parts:
        if part == 0:
            continue
        flow = CashFlow(
            CashFlowKind.FEE, -part, report.currency, order.asset_id, f"buy-in:{strategy_id}"
        )
        portfolio = PortfolioEngine.apply_cash_flow(portfolio, flow, report.timestamp)
    return evolve(state, portfolio=portfolio)


def _trading_step(
    state: ExecutionPipelineState, asset_id: str, quantity: Decimal
) -> Decimal | None:
    """What a forced trade moves in: whole lots where declared, whole units where the book is."""

    economics = _economics_of(state, asset_id)
    lot = None if economics is None else economics.lot
    whole = _whole_units(state) or quantity == quantity.to_integral_value()
    return lot.lot_size if lot is not None else (Decimal("1") if whole else None)


def _known_controls(state: ExecutionPipelineState) -> TradingControls | KnownControls | None:
    """The controls the order gate reads: the declared ones, with any delivered (FUT-044).

    A run delivered none reads the declared controls as it always has.
    """

    registry = state.config.instruments
    declared = None if registry is None else registry.controls
    delivered = state.market.controls
    if not delivered:
        return declared
    return KnownControls(declared, delivered)


def _venue_blocks(state: ExecutionPipelineState, asset_id: str, at: float, price: Decimal) -> bool:
    """Whether the venue's controls stop a trade in ``asset_id`` at ``price`` (FUT-020, FUT-044).

    Halted -- the instrument, or its listing venue -- or ``price`` outside the
    band in force, by what was declared and what was delivered by ``at``. A
    run with neither costs one test.
    """

    controls = _known_controls(state)
    if controls is None:
        return False
    record = _declared(state, asset_id)
    venue = "" if record is None else record.exchange
    if controls.halt(asset_id, venue, at) is not None:
        return True
    if state.execution.reopened:
        # An auction extended because its price was outside the band: nothing
        # trades until it is held again (FUT-033).
        reopening = state.execution.reopened.get(asset_id)
        extended_to = None if reopening is None else reopening.extended_to
        if extended_to is not None and at < extended_to:
            return True
    # A band rule with no current reference: the venue's limits are unknown,
    # so nothing trades until one is published (FUT-028).
    if controls.unbanded(asset_id, at) is not None:
        return True
    band = controls.band(asset_id, at, None if record is None else record.tick)
    return band is not None and not band.admits(price)


def _band_terms(
    state: ExecutionPipelineState, request: OrderRequest, at: float
) -> tuple[str | None, OrderRequest]:
    """A limit priced beyond the band in force, refused or capped as it declares (FUT-020).

    Returns why the request is refused, or ``None`` and the request -- its limit
    moved to the band's edge when the band caps. A market order, and an order
    in an instrument with no band in force, is returned as it is.
    """

    controls = _known_controls(state)
    if controls is None:
        return None, request
    limit = request.terms.limit_price
    if limit is None:
        return None, request
    declared = _declared(state, request.asset_id)
    band = controls.band(request.asset_id, at, None if declared is None else declared.tick)
    if band is None or band.admits(limit):
        return None, request
    if band.beyond is BandAction.REFUSE:
        return (
            f"The limit {limit} is outside the venue's price band in force at {at!r} "
            f"({band.lower} to {band.upper}), and the venue refuses an order priced beyond it."
        ), request
    edge = band.upper if limit > band.upper else band.lower
    record = _declared(state, request.asset_id)
    if record is not None and record.tick is not None and edge >= 0:
        # A cap lands on the grid inside the band: a buy capped at the limit up
        # rounds down, a sell at the limit down rounds up.
        inward = RoundingDirection.DOWN if edge == band.upper else RoundingDirection.UP
        edge = round_to_tick(edge, record.tick.tick_size_at(edge), inward)
    return None, replace(request, terms=replace(request.terms, limit_price=edge))


def _tick_refusal(state: ExecutionPipelineState, request: OrderRequest) -> str | None:
    """Why ``request``'s limit or stop is off its venue's declared grid, or ``None``.

    Read only for a priced order in an instrument declaring a tick schedule; a
    negative price is refused, since no band of a published grid covers one.
    """

    terms = request.terms
    if terms.limit_price is None and terms.stop_price is None:
        return None
    record = _declared(state, request.asset_id)
    if record is None or record.tick is None:
        return None
    for price, what in ((terms.limit_price, "limit"), (terms.stop_price, "stop")):
        if price is None:
            continue
        if price < 0:
            return (
                f"The {what} {price} is negative, and {record.symbol}'s declared price grid "
                "covers no negative price."
            )
        tick = record.tick.tick_size_at(price)
        if not is_on_tick(price, tick):
            return (
                f"The {what} {price} is not on {record.symbol}'s price grid: the venue quotes "
                f"it in steps of {tick} there, and refuses a price between them."
            )
    return None


def _margin_unit(
    state: ExecutionPipelineState, asset_id: str, terms: MarginTerms, rates: FxRates, at: float
) -> MarginHolding | None:
    """A holding of none of ``asset_id``, with its per-unit figures: what an order would add."""

    price = state.market_prices.get(asset_id)
    if price is None:
        return None
    unit_value = _unit_value(
        state, asset_id, _price_in_base(state, asset_id, price, rates, at)
    ).copy_abs()
    unit_initial = _unit_margin(state, asset_id, terms, unit_value, rates, at)
    if terms.basis is MarginBasis.VALUE_RATE:
        unit_maintenance = ACCOUNTING_CONTEXT.multiply(unit_value, terms.maintenance)
    else:
        unit_maintenance = ACCOUNTING_CONTEXT.multiply(
            unit_initial, ACCOUNTING_CONTEXT.divide(terms.maintenance, terms.initial)
        )
    economics = _economics_of(state, asset_id)
    pays = economics is None or economics.settlement.pays_notional
    registry = state.config.instruments
    model = None if registry is None else registry.margin_model
    option = None
    if isinstance(model, ScenarioMargin) and asset_id in model.repriced:
        record = _declared(state, asset_id)
        assert record is not None
        base = state.portfolio.account.base_currency
        units = state.portfolio.account.currency_units

        def in_base(amount: Decimal, currency: str) -> Decimal:
            if currency == base:
                return amount
            return rates.convert(amount, currency, base, at, units=units).converted

        option = _option_risk(state, record, record.currency, in_base, at)
    return MarginHolding(
        asset_id,
        Decimal("0"),
        terms,
        Decimal("0"),
        Decimal("0"),
        unit_initial,
        Decimal("0"),
        unit_value,
        unit_maintenance,
        terms.haircut if pays else Decimal("0"),
        option,
    )


def _projected_margin(
    state: ExecutionPipelineState, request: OrderRequest, rates: FxRates, at: float
) -> tuple[Decimal, Decimal] | None:
    """Margin equity and the initial requirement, were ``request`` to fill (FUT-019).

    The declared model is asked for the book as it would be: every margined
    position held, every working order that grows one, and this order -- so an
    order that offsets a held position is credited only as the model credits
    it, and one in an instrument it does not cover only by its own terms.
    ``None`` when the order's instrument declares no margin terms or no price.
    """

    registry = state.config.instruments
    if registry is None:
        return None
    record = _declared(state, request.asset_id)
    if record is None or record.margin is None:
        return None
    margin = margin_position(state, rates, at)
    if margin is None:
        nav = _own_equity(state.portfolio, rates, at)
        margin = MarginPosition(nav, Decimal("0"), Decimal("0"), (), registry.margin_model)
    ctx = ACCOUNTING_CONTEXT
    held = {holding.asset_id: holding for holding in margin.holdings}
    added: dict[str, MarginHolding] = {}
    quantities: dict[str, Decimal] = {}

    def grow(asset_id: str, terms: MarginTerms, signed: Decimal) -> bool:
        if asset_id not in held and asset_id not in added:
            unit = _margin_unit(state, asset_id, terms, rates, at)
            if unit is None:
                return False
            added[asset_id] = unit
        base = held[asset_id].quantity if asset_id in held else Decimal("0")
        quantities[asset_id] = ctx.add(quantities.get(asset_id, base), signed)
        return True

    for asset_id in registry.margined or ():
        margined = _declared(state, asset_id)
        if margined is None or margined.margin is None:
            continue
        for order_id in state.oms.working_orders_for(asset_id):
            order = state.oms.orders.find(order_id)
            remaining = order.remaining_quantity
            signed = remaining if order.side is OMSSide.BUY else -remaining
            if _growth_of(state, asset_id, signed):
                grow(asset_id, margined.margin, signed)
    if not grow(request.asset_id, record.margin, _signed(request)):
        return None
    equity, initial, _ = margin.figures(quantities, tuple(added.values()))
    return equity, initial


# Public names keep the module they are read from (GAP-34): the manifest, every
# identity and every pickled reference name them there.
margin_position.__module__ = "alphalab.runtime.execution_pipeline"
