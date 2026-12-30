"""Trade records, prices, snapshots and settlement refusals.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Final

from alphalab.analytics.attribution import TradeRecord
from alphalab.analytics.engine import PortfolioSnapshot
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.evolve import evolve
from alphalab.common.ids import id_position_after
from alphalab.common.instant import seconds_between
from alphalab.common.persistent_map import PersistentMap
from alphalab.conventions.economics import InstrumentEconomics
from alphalab.core.contribution import StrategyContribution
from alphalab.core.enums import AssetType
from alphalab.core.enums import Side as CoreSide
from alphalab.core.order_request import OrderRequest
from alphalab.execution.report import ExecutionReport
from alphalab.instrument.economics import economics_for
from alphalab.instrument.exceptions import InstrumentInputError
from alphalab.instrument.terms import FxTerms
from alphalab.market.bar import Bar
from alphalab.market.depth import DEPTH_INPUTS, DepthInput, DepthOrderEvent, DepthSnapshot
from alphalab.market.events import (
    BarClosed,
    BookUpdated,
    MarketEvent,
    QuoteReceived,
    SnapshotCreated,
    TickReceived,
    TradeReceived,
)
from alphalab.market.quote import Quote
from alphalab.market.tick import Tick
from alphalab.oms.status import Side as OMSSide
from alphalab.portfolio.engine import PortfolioState
from alphalab.portfolio.events import (
    PortfolioEvent,
    PositionClosed,
    PositionExchanged,
    PositionReduced,
)
from alphalab.portfolio.fx import NO_RATES, FxRates
from alphalab.portfolio.money import to_money
from alphalab.portfolio.position import Position
from alphalab.portfolio.settlement import _indexed
from alphalab.portfolio.valuation import PortfolioValuation, PortfolioValuationSnapshot
from alphalab.runtime._pipeline.alternatives import _aside, _counting
from alphalab.runtime._pipeline.economics import _economics_of, _recorded_notional
from alphalab.runtime._pipeline.instruments import _expired_at
from alphalab.runtime._pipeline.model import ExecutionPipelineState, SettlementRefusal
from alphalab.runtime._pipeline.risk_sync import _sync_risk_from_portfolio
from alphalab.runtime._pipeline.settlement import _fx_refusal
from alphalab.runtime.exceptions import RuntimeValidationError

#: Two, the divisor of a quote's mid: one value rather than a literal parsed on
#: every record (v4.3, WS-15, TD-140).
_TWO: Final = Decimal("2")

#: What a fill that closed nothing realized, at the cent (v4.4, FUT-054).
_NOTHING_REALIZED: Final = Decimal("0.00")


def _settlement_refusal(
    state: ExecutionPipelineState, asset_id: str, timestamp: float
) -> SettlementRefusal | None:
    """Whether this run may trade ``asset_id``, and why not.

    Seam 1 of ADR-0028, and the only place the authority is exercised. One
    ``record_for`` lookup on the happy path, taken per *request* rather than per
    event or per fill: per event would pay for instruments the run never names,
    and per fill would be too late -- an order would already exist, holding a
    reservation and a contribution entry.

    Returns ``None`` -- meaning "trade it" -- in three situations that are
    deliberately not distinguished, because a run that may trade an instrument
    has no use for the reason:

    * no registry is configured, so this run has no currency authority and books
      in its settlement currency exactly as it did before v2.12;
    * the registry does not hold the asset, which is
      :attr:`UnpricedReason.NOT_REGISTERED`'s question, not this one;
    * the instrument settles here, and declares economics the book can be kept
      by -- or needs none, being fully paid (ledger ACC-005).

    The one ``record_for`` answers both questions and names the instrument in a
    refusal, rather than only its identifier.
    """

    registry = state.config.instruments
    if registry is None:
        return None

    settlement = state.config.currency
    permitted = state.config.settlement_currencies
    record = registry.record_for(asset_id)
    if record is None:
        return None
    currency = record.currency
    named = f"{record.symbol} on {record.exchange}"
    if record.asset_type is AssetType.INDEX:
        # v4.1.1 (FUT-013): an index is a value contracts settle against.
        return SettlementRefusal(
            asset_id=asset_id,
            instrument_currency=currency,
            settlement_currency=settlement,
            detail=(
                f"{named} is an index: a reference value, not something held. Trade a "
                "contract on it; the request was dropped before it reached the OMS."
            ),
            timestamp=timestamp,
        )
    if record.last_trade_at is not None and timestamp > record.last_trade_at:
        # v4.1.1 (FUT-012): an expired contract trades no more, here or anywhere.
        return SettlementRefusal(
            asset_id=asset_id,
            instrument_currency=currency,
            settlement_currency=settlement,
            detail=(
                f"{named} stopped trading at {record.last_trade_at!r} and the request is at "
                f"{timestamp!r}: an expired contract is not traded. The request was dropped "
                "before it reached the OMS; a position still held is closed by its "
                "ContractSettlement."
            ),
            timestamp=timestamp,
        )
    if isinstance(record.terms, FxTerms):
        refused = _fx_refusal(state, record)
        if refused is not None:
            return SettlementRefusal(
                asset_id=asset_id,
                instrument_currency=currency,
                settlement_currency=settlement,
                detail=f"{refused} The request was dropped before it reached the OMS.",
                timestamp=timestamp,
            )
    if currency in permitted:
        # Since v3.11 a request must also be one the book can be kept by: a
        # future or an option declaring no economics has a multiplier and a
        # settlement nothing can supply (ACC-005), and is refused here, before
        # an order exists, rather than booked as a share.
        try:
            economics_for(record.asset_type, record.economics, named)
        except InstrumentInputError as exc:
            return SettlementRefusal(
                asset_id=asset_id,
                instrument_currency=currency,
                settlement_currency=settlement,
                detail=f"{exc} The request was dropped before it reached the OMS.",
                timestamp=timestamp,
            )
        return None

    settles = ", ".join(repr(each) for each in sorted(permitted))
    return SettlementRefusal(
        asset_id=asset_id,
        instrument_currency=currency,
        settlement_currency=settlement,
        detail=(
            f"{named} trades in {currency!r} and this pipeline settles in "
            f"{settles}, so it cannot be traded here. The request was dropped "
            "before it reached the OMS and the capital it held was released. "
            f"Add {currency!r} to ExecutionPipelineConfig.also_settles to trade it "
            "here -- which makes this book multi-currency, so every valuation of it "
            "then needs an FxRates table covering the pair -- or trade an instrument "
            f"that settles in one of {settles}. This is a settlement boundary, not a "
            "missing FX rate."
        ),
        timestamp=timestamp,
    )


def _trade_record(
    report: ExecutionReport,
    fill_events: Sequence[PortfolioEvent],
    opened_at: float | None,
    contributions: tuple[StrategyContribution, ...],
    sector: str | None,
    economics: InstrumentEconomics | None,
) -> TradeRecord:
    """Build the analytics trade record for one execution report.

    A pure formatter: every fact it records is handed to it. ``sector`` is
    resolved by :func:`_sector_for` at the call site, which is what keeps this
    function free of the pipeline state and keeps the registry read at one
    place.

    ``fill_events`` are only the portfolio events this fill produced. Scanning
    the whole portfolio history instead would attribute an earlier close's
    realized P&L to an opening fill that realized nothing.

    A fill that *reduced or closed* a position gets a holding period measured
    from that position's ``opened_at``. A fill that opened or increased one gets
    ``None``: it has held nothing, and the ``0.0`` this field carried until v2.6
    was a measurement that was never made -- it made ``avg_holding_period`` a
    mean of zeros.

    ``sector`` is the classification **as of this fill**, and it is copied here
    rather than referenced, which is what stops a later reclassification from
    rewriting a completed run's attribution (ADR-0027 decision 5). ``None``
    remains an honest absence; ``"UNCLASSIFIED"`` presented one fictional bucket
    as though it were a breakdown and is not coming back.
    """

    realized = _NOTHING_REALIZED
    holding_period: float | None = None
    for evt in fill_events:
        # PositionReduced(timestamp, account_id, asset_id, reduced_quantity, price, realized_pnl)
        # PositionClosed(timestamp, account_id, asset_id, price, realized_pnl)
        if isinstance(evt, (PositionReduced, PositionClosed)):
            realized = evt.realized_pnl
            if opened_at is not None:
                holding_period = seconds_between(opened_at, report.timestamp)
            break

    return TradeRecord(
        report.execution_id,  # trade_id
        report.asset_id,
        sector,  # sector_id
        realized,  # realized_pnl
        _recorded_notional(economics, report.fill_quantity, report.fill_price),  # notional_value
        holding_period,  # holding_period_seconds
        contributions,
    )


def _market_prices_with_event(
    prices: Mapping[str, Decimal], update: tuple[str, Decimal] | None
) -> Mapping[str, Decimal]:
    """``prices`` with the event's price set, sharing structure with ``prices``.

    Until v3.10 every event copied the whole map to change one entry (PRF-001).
    A map read back from a snapshot is a plain ``dict``, and becomes persistent
    at its first event.
    """

    if update is None:
        return prices
    asset_id, price = update
    persistent = prices if isinstance(prices, PersistentMap) else PersistentMap(prices)
    return persistent.set(asset_id, price)


def _event_payload(event: MarketEvent) -> object:
    if isinstance(event, QuoteReceived):
        return event.quote
    if isinstance(event, BarClosed):
        return event.bar
    if isinstance(event, TickReceived):
        return event.tick
    return None


def price_refusal(state: ExecutionPipelineState, payload: object) -> str | None:
    """Why the prices ``payload`` carries cannot be used for its instrument, or ``None``.

    The price gate (ledger ACC-007). Market data no longer refuses a negative
    print -- a price is data -- so the question of whether one is usable moves
    here, where the registry that declares each instrument's economics is. Every
    instrument's mark must be positive and no price it shows negative, unless
    its economics allow negative prices, and then every price need only be
    finite. A quote's zero bid is still data -- no bids -- and is accepted.

    Costs nothing for ordinary data: the registry is read only when a price is
    not positive. :meth:`~alphalab.runtime.run.RunEngine.advance` asks before a
    record is published and records a refused one as skipped; the pipeline
    refuses one reaching it directly.
    """

    if isinstance(payload, Quote):
        asset_id = payload.asset_id
        mark = ACCOUNTING_CONTEXT.divide(ACCOUNTING_CONTEXT.add(payload.bid, payload.ask), _TWO)
        shown: tuple[Decimal, ...] = (payload.bid, payload.ask)
    elif isinstance(payload, Bar):
        asset_id = payload.asset_id
        mark = payload.close
        shown = (payload.open, payload.high, payload.low, payload.close)
    elif isinstance(payload, Tick):
        asset_id, mark, shown = payload.asset_id, payload.price, (payload.price,)
    elif isinstance(payload, DEPTH_INPUTS):
        return _depth_refusal(state, payload)
    else:
        return None
    expired = _expired_at(state, asset_id)
    if expired is not None and payload.timestamp > expired:
        return (
            f"{asset_id} stopped trading at {expired!r} and this record is at "
            f"{payload.timestamp!r}: an expired contract has no price to mark or trade on "
            "(FUT-012), so the record is refused."
        )
    if mark > 0:
        # all() over ``shown``, its comparisons in the same order and stopping
        # at the same one, without building a generator (v4.3, WS-15, TD-140).
        for price in shown:
            if not price >= 0:
                break
        else:
            return None
    economics = _economics_of(state, asset_id)
    if economics is not None and economics.allows_negative_prices:
        return None
    return (
        f"{asset_id} is priced at {mark} (showing {', '.join(str(p) for p in shown)}): its "
        "prices must be positive unless its declared economics allow negative prices "
        "(ACC-007), so the record is refused rather than marked or traded on."
    )


def _depth_refusal(state: ExecutionPipelineState, payload: DepthInput) -> str | None:
    """The price gate for a depth record (ADR-0070): every price it shows positive.

    A book shows no spread until it holds both sides, so a depth record is held
    to its prices, not a mark: each level's, each change's or the order's must
    be positive, unless the instrument's declared economics allow negative
    prices. A book's empty side is shown by no level, never by a level at zero.
    An expired contract's depth is refused as its quotes are (FUT-012).
    """

    asset_id = payload.asset_id
    expired = _expired_at(state, asset_id)
    if expired is not None and payload.timestamp > expired:
        return (
            f"{asset_id} stopped trading at {expired!r} and this depth record is at "
            f"{payload.timestamp!r}: an expired contract has no book to trade on (FUT-012), "
            "so the record is refused."
        )
    shown: tuple[Decimal, ...]
    if isinstance(payload, DepthSnapshot):
        shown = tuple([level.price for level in payload.bids + payload.asks])
    elif isinstance(payload, DepthOrderEvent):
        shown = (payload.price,)
    else:
        shown = tuple([change.price for change in payload.changes])
    for price in shown:
        if not price > 0:
            break
    else:
        return None
    economics = _economics_of(state, asset_id)
    if economics is not None and economics.allows_negative_prices:
        return None
    return (
        f"{asset_id}'s depth record shows {', '.join(str(p) for p in shown)}: its prices must "
        "be positive unless its declared economics allow negative prices (ACC-007), so the "
        "record is refused rather than replayed into its book."
    )


def _market_price(event: MarketEvent) -> tuple[str, Decimal] | None:
    if isinstance(event, QuoteReceived):
        quote = event.quote
        # The midpoint, in the pinned context: a price the whole run reads must
        # not depend on the caller's decimal precision (ACC-004).
        mid = ACCOUNTING_CONTEXT.divide(ACCOUNTING_CONTEXT.add(quote.bid, quote.ask), _TWO)
        return quote.asset_id, mid
    if isinstance(event, BarClosed):
        return event.bar.asset_id, event.bar.close
    if isinstance(event, TickReceived):
        return event.tick.asset_id, event.tick.price
    return None


def _own_market(state: ExecutionPipelineState, event: MarketEvent, asset_id: str) -> MarketEvent:
    """The market an order in ``asset_id`` meets at ``event``: its own instrument's (V44-F24).

    ``event``, when it is about that instrument. Otherwise what the instrument last
    showed, at ``event``'s instant: the quote, print or bar its mark came from,
    so the spread around the mark, the size there and the price a stop is reached
    by are read where the mark is. That is the latest of its quote, its print and
    its bar of ``event``'s own interval, when that shows the mark -- of two at one
    instant, the one that does -- and otherwise the latest with every other bar
    of its own counted. A split restates the mark until the instrument's next
    event, and what it last showed is restated with it.

    An event showing nothing, when the instrument has shown nothing: its mark
    was stated for it.
    """

    if _about(event) == asset_id:
        return event
    last, ratio = _last_market(state, event, asset_id)
    if last is None:
        return MarketEvent(event.event_id, event.timestamp)
    if ratio is not None:
        last = _split_as(last, ratio)
    if isinstance(last, Quote):
        return QuoteReceived(event.event_id, event.timestamp, last)
    if isinstance(last, Tick):
        return TickReceived(event.event_id, event.timestamp, last)
    return BarClosed(event.event_id, event.timestamp, last)


def _last_market(
    state: ExecutionPipelineState, event: MarketEvent | None, asset_id: str
) -> tuple[Quote | Tick | Bar | None, Decimal | None]:
    """What ``asset_id`` last showed, and the ratio of a split since (:func:`_own_market`)."""

    market, mark = state.market, state.market_prices[asset_id]
    shown: list[Quote | Tick | Bar | None] = [
        market.latest_quotes.get(asset_id),
        market.latest_ticks.get(asset_id),
    ]
    if isinstance(event, BarClosed):
        # Its bar of the same interval, found by name: a run over many
        # instruments' bars does not look through them all for each order.
        shown.append(market.latest_bars.get(f"{asset_id}_{event.bar.timeframe.code}"))
    last = _latest_shown(shown, mark)
    if last is None or _shown_price(last) != mark:
        shown.extend(bar for bar in market.latest_bars.values() if bar.asset_id == asset_id)
        last = _latest_shown(shown, mark)
    if last is None:
        return None, None
    price = _shown_price(last)
    if price != mark and price != 0:
        return last, ACCOUNTING_CONTEXT.divide(price, mark)
    return last, None


def _about(event: MarketEvent | None) -> str | None:
    """The instrument ``event`` is about, or ``None`` when it names none."""

    if isinstance(event, QuoteReceived):
        return event.quote.asset_id
    if isinstance(event, BarClosed):
        return event.bar.asset_id
    if isinstance(event, TickReceived | TradeReceived):
        return event.tick.asset_id
    if isinstance(event, BookUpdated | SnapshotCreated):
        return event.snapshot.asset_id
    return None


def _latest_shown(
    shown: Sequence[Quote | Tick | Bar | None], mark: Decimal
) -> Quote | Tick | Bar | None:
    """The latest of ``shown``; at one instant, one whose price is ``mark``; then the first."""

    return max(
        (each for each in shown if each is not None),
        key=lambda each: (each.timestamp, _shown_price(each) == mark),
        default=None,
    )


def _shown_price(shown: Quote | Tick | Bar) -> Decimal:
    """The price ``shown`` marks its instrument at, as :func:`_market_price` reads its event."""

    if isinstance(shown, Quote):
        return ACCOUNTING_CONTEXT.divide(ACCOUNTING_CONTEXT.add(shown.bid, shown.ask), _TWO)
    return shown.price if isinstance(shown, Tick) else shown.close


def _split_as(shown: Quote | Tick | Bar, ratio: Decimal) -> Quote | Tick | Bar:
    """``shown`` in the units of a split of ``ratio`` new for one old: price over, size times."""

    ctx = ACCOUNTING_CONTEXT
    if isinstance(shown, Quote):
        return evolve(
            shown,
            bid=ctx.divide(shown.bid, ratio),
            ask=ctx.divide(shown.ask, ratio),
            bid_size=ctx.multiply(shown.bid_size, ratio),
            ask_size=ctx.multiply(shown.ask_size, ratio),
        )
    if isinstance(shown, Tick):
        return evolve(
            shown,
            price=ctx.divide(shown.price, ratio),
            quantity=ctx.multiply(shown.quantity, ratio),
        )
    return evolve(
        shown,
        open=ctx.divide(shown.open, ratio),
        high=ctx.divide(shown.high, ratio),
        low=ctx.divide(shown.low, ratio),
        close=ctx.divide(shown.close, ratio),
        volume=ctx.multiply(shown.volume, ratio),
        vwap=None if shown.vwap is None else ctx.divide(shown.vwap, ratio),
    )


def _exchanged_part(
    state: ExecutionPipelineState,
    held: Position,
    shares: tuple[tuple[str, Decimal], ...],
    part: Mapping[str, Decimal],
    timestamp: float,
) -> tuple[Position, tuple[Decimal, Decimal] | None, tuple[tuple[str, Decimal], ...]]:
    """The part of ``held`` an exchange takes, what it leaves, and whose it is (FUT-030).

    Raises:
        RuntimeValidationError: If a strategy's part is not of its own share --
            another side, or more than it holds.
    """

    ctx = ACCOUNTING_CONTEXT
    own = dict(shares)
    for strategy_id, units in part.items():
        share = own.get(strategy_id, Decimal("0"))
        if units != 0 and ((units > 0) != (share > 0) or units.copy_abs() > share.copy_abs()):
            raise RuntimeValidationError(
                f"{strategy_id}'s part of {held.asset_id}, {units}, is not of its holding of "
                f"{share}."
            )
    taken = tuple((sid, units) for sid, units in sorted(part.items()) if units != 0)
    units = sum((u for _, u in taken), Decimal("0"))
    if units == held.quantity:
        return held, None, taken
    basis = to_money(
        ctx.divide(ctx.multiply(held.basis, units.copy_abs()), held.quantity.copy_abs()),
        held.currency,
        state.portfolio.account.currency_units,
    )
    exchanged = held._rebased(units, basis, held.realized_pnl, held.market_price, timestamp)
    return exchanged, (ctx.subtract(held.quantity, units), ctx.subtract(held.basis, basis)), taken


def _undelivered(state: ExecutionPipelineState, asset_id: str, at: float, use: str) -> Decimal:
    """Units of ``asset_id`` an exchange owes, undelivered at ``at`` and not usable for ``use``.

    The pending deliveries whose convention does not allow ``use`` -- "sellable"
    or "collateral" (FUT-037).
    """

    total = Decimal("0")
    for entry in state.portfolio.unsettled:
        if (
            entry.delivery is not None
            and entry.asset_id == asset_id
            and entry.pending_at(at)
            and use not in entry.delivery.split(",")
        ):
            total = ACCOUNTING_CONTEXT.add(total, entry.quantity)
    return total


def _undelivered_refusal(
    state: ExecutionPipelineState, request: OrderRequest, at: float
) -> str | None:
    """Why ``request`` would sell units an exchange has not yet delivered, or ``None`` (FUT-037).

    Read only for a sale in an instrument with a delivery pending: the holding
    after it -- filled, every working order and this one -- must keep the units
    owed and not yet delivered, unless their convention lets them be sold.
    """

    unsettled = state.portfolio.unsettled
    if request.side is not CoreSide.SELL or not unsettled or not _indexed(unsettled).delivers:
        return None
    owed = _undelivered(state, request.asset_id, at, "sellable")
    if owed <= 0:
        return None
    position = state.portfolio.positions.get(request.asset_id)
    held = Decimal("0") if position is None else position.quantity
    for order in _counting(state, request.asset_id, _aside(state, request)):
        if order.side is OMSSide.SELL:
            held = ACCOUNTING_CONTEXT.subtract(held, order.remaining_quantity)
    after = ACCOUNTING_CONTEXT.subtract(held, request.quantity)
    if after >= owed:
        return None
    return (
        f"Selling {request.quantity} {request.asset_id} would sell units an exchange owes and "
        f"has not delivered: {owed} are pending delivery, and are not sold before they arrive."
    )


def _units_exchanged(
    portfolio: PortfolioState, holding: str, effective_at: float
) -> Decimal | None:
    """How many units of ``holding`` its exchange at ``effective_at`` exchanged, signed (FUT-034).

    As the exchange's :class:`~alphalab.portfolio.events.PositionExchanged`
    recorded them; ``None`` when the run's events hold none.
    """

    for event in reversed(portfolio.events.to_tuple()):
        if (
            isinstance(event, PositionExchanged)
            and event.asset_id == holding
            and event.timestamp == effective_at
        ):
            return event.quantity
    return None


def _after_book_change(
    state: ExecutionPipelineState,
    portfolio: PortfolioState,
    timestamp: float,
    rates: FxRates,
) -> ExecutionPipelineState:
    """``state`` with ``portfolio`` booked, risk resynced and an equity point recorded."""

    risk = _sync_risk_from_portfolio(
        state.risk, portfolio, state.config.instruments, rates, as_of=timestamp
    )
    snapshot = _portfolio_snapshot(portfolio, state.config.currency, timestamp, rates)
    return evolve(
        state,
        portfolio=portfolio,
        risk=risk,
        portfolio_snapshots=state.portfolio_snapshots.append(snapshot),
        id_position=id_position_after(state.id_position),
    )


def _portfolio_snapshot(
    portfolio: PortfolioState,
    currency: str,
    timestamp: float,
    rates: FxRates = NO_RATES,
) -> PortfolioSnapshot:
    """Project the canonical portfolio valuation into the analytics snapshot.

    ``rates`` is threaded rather than defaulted at the call sites, because a
    multi-currency book cannot be valued without one and a snapshot that
    silently dropped a currency is the v2.7 defect ADR-0020 removed. A
    single-currency book converts nothing and never reads the table.
    """

    return _analytics_snapshot(
        PortfolioValuation.snapshot(portfolio, timestamp, currency, rates), timestamp
    )


def _analytics_snapshot(
    valuation: PortfolioValuationSnapshot, timestamp: float
) -> PortfolioSnapshot:
    """The analytics projection of one valuation."""

    return PortfolioSnapshot(
        timestamp,
        valuation.equity,
        valuation.cash,
        valuation.long_value,
        valuation.short_value,
    )


# Public names keep the module they are read from (GAP-34): the manifest, every
# identity and every pickled reference name them there.
price_refusal.__module__ = "alphalab.runtime.execution_pipeline"
