"""End-to-end execution pipeline orchestration.

This module connects the existing pure subsystem engines without introducing
replacement domain models. Boundary conversions stay here so package ownership
remains explicit and the canonical core entities are preserved.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Final
from uuid import UUID

from alphalab.allocation.engine import AllocationEngine
from alphalab.analytics.attribution import TradeRecord
from alphalab.analytics.engine import AnalyticsEngine
from alphalab.common.append_log import AppendOnlyLog
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT, in_accounting_context, unpinned
from alphalab.common.evolve import evolve
from alphalab.common.ids import current_id_position, id_position_after, new_id
from alphalab.common.instant import instant_key, seconds_between
from alphalab.common.order_terms import TimeInForce
from alphalab.core.fill import Fill as CoreFill
from alphalab.core.trade import Trade as CoreTrade
from alphalab.execution.algorithms import ChildOrder
from alphalab.execution.feedback import VenueAsk
from alphalab.execution.fill import FillStatus
from alphalab.execution.policy import (
    FillDecision,
    FillPolicy,
    ImmediateFill,
    LatencyPricing,
    StaticFill,
)
from alphalab.execution.queue import QueueBook, QueueReach, QueueTurn, reads_orders
from alphalab.execution.report import ExecutionReport
from alphalab.execution.state import ExecutionState
from alphalab.instrument.controls import (
    DeliveredAuction,
    DeliveredControl,
)
from alphalab.instrument.economics import economics_for
from alphalab.instrument.terms import (
    ForwardContractTerms,
    FutureTerms,
    FxKind,
    FxTerms,
    OptionTerms,
)
from alphalab.market.bar import Bar
from alphalab.market.depth import DEPTH_INPUTS, DepthOrderEvent
from alphalab.market.engine import MarketEngine
from alphalab.market.events import (
    BarClosed,
    MarketEvent,
)
from alphalab.market.exceptions import MarketValidationError, UnsupportedRecordError
from alphalab.market.quote import Quote
from alphalab.market.record import MarketRecord
from alphalab.market.state import MarketState
from alphalab.market.tick import Tick
from alphalab.oms.ids import OrderId
from alphalab.oms.order import Order as OMSOrder
from alphalab.oms.state import OMSState
from alphalab.oms.status import OrderStatus, OrderType
from alphalab.options.expiration import SettlementStyle
from alphalab.portfolio.corporate_actions import (
    Assignment,
    CashFlow,
    CashFlowKind,
    ContractSettlement,
    Exercise,
    ForwardDelivery,
    HoldingExchange,
    OptionExpiry,
    Split,
)
from alphalab.portfolio.engine import PortfolioEngine, PortfolioState
from alphalab.portfolio.events import (
    PositionClosed,
    PositionReduced,
)
from alphalab.portfolio.exceptions import InsufficientFundsError, InvalidTransactionError
from alphalab.portfolio.fx import (
    NO_RATES,
    FxConversion,
    FxRate,
    FxRates,
)
from alphalab.portfolio.money import to_money
from alphalab.portfolio.settlement import (
    DeliveryConvention,
    PaymentChange,
    payment_chain,
)
from alphalab.risk.engine import RiskEngine
from alphalab.risk.surfaces import ObservedSurface
from alphalab.runtime._pipeline.amendments import (
    _alternatives_asked,
    _ask_refused,
    _instructions_requested,
    _instructs,
    _made_there,
)
from alphalab.runtime._pipeline.auctions import (
    _auctions_declared,
    _fill_met_orders,
    _fill_working_orders,
)
from alphalab.runtime._pipeline.between import (
    _delivered_between,
    _exchanged_between,
    _expired_between,
)
from alphalab.runtime._pipeline.calendars import _require_ndfs_fixed, _settles_at
from alphalab.runtime._pipeline.capital import _asked_in_turn
from alphalab.runtime._pipeline.cash import _spends_what_is_owed
from alphalab.runtime._pipeline.common import _NO_LOTS as _NO_LOTS
from alphalab.runtime._pipeline.common import _NO_MINIMUMS as _NO_MINIMUMS
from alphalab.runtime._pipeline.common import _NO_MULTIPLIERS as _NO_MULTIPLIERS
from alphalab.runtime._pipeline.common import _NO_ROUTING, _Routed, _with_untold
from alphalab.runtime._pipeline.context import _populate_context as _populate_context
from alphalab.runtime._pipeline.dated_terms import _in_effect
from alphalab.runtime._pipeline.displayed import (
    _Book,
    _book_for,
    _book_met,
    _first,
    _on_their_way,
    _split_books,
    _Taken,
    _taken_off,
    _takes,
)
from alphalab.runtime._pipeline.displayed import _child_to_take as _child_to_take
from alphalab.runtime._pipeline.displayed import _shown_book as _shown_book
from alphalab.runtime._pipeline.economics import (
    _EXPIRING,
    _REDEEMED,
    _multiplier,
    _recorded_notional,
    _unit_value,
)
from alphalab.runtime._pipeline.economics import _NO_WORKING as _NO_WORKING
from alphalab.runtime._pipeline.economics import _working_shares as _working_shares
from alphalab.runtime._pipeline.exchange import (
    _exchange_plan,
    _package_values,
    _require_adjusted_for,
    _require_exchange_adjusted,
)
from alphalab.runtime._pipeline.exercises import (
    _instructed_at_the_end,
    _parts_exercised,
    _resolve_option,
)
from alphalab.runtime._pipeline.failures import _closing_what_failed
from alphalab.runtime._pipeline.feedback import (
    _answered,
    _answers_heard,
    _child_fill_told,
    _deliver_feedback,
    _deliver_instant,
    _ended_between_records,
    _heard,
    _hears,
    _news_events,
    _told,
    _wants_child_fills,
    wants_observation,
)
from alphalab.runtime._pipeline.feedback import _instant_assets as _instant_assets
from alphalab.runtime._pipeline.fx_margin import _require_marginable
from alphalab.runtime._pipeline.fx_margin_calls import _fx_margin_calls
from alphalab.runtime._pipeline.instruments import _currency_of as _currency_of
from alphalab.runtime._pipeline.instruments import (
    _declared,
    _declared_option,
    _deliverable_multiplier,
    _forward_settlement,
    _fx_record,
    _held,
    _require_in_window,
    _require_no_working_orders,
    _require_not_before_last_event,
    _require_settlement_value,
    _strategy_parts,
)
from alphalab.runtime._pipeline.instruments import _sector_for as _sector_for
from alphalab.runtime._pipeline.instruments import _sector_of as _sector_of
from alphalab.runtime._pipeline.instruments import held_past_expiry as held_past_expiry
from alphalab.runtime._pipeline.lifecycle import (
    _covered,
    _deliver,
    _lifecycle_fill,
    _require_deliverable,
)
from alphalab.runtime._pipeline.margin import _strategy_shorts, _venue_blocks
from alphalab.runtime._pipeline.margin import margin_position as margin_position
from alphalab.runtime._pipeline.margin_calls import _buy_ins, _margin_call

# The step's helpers and public types, in the internal modules (v4.3, GAP-34). Each
# name another module imports from here is re-exported by name.
from alphalab.runtime._pipeline.model import BorrowClaim as BorrowClaim
from alphalab.runtime._pipeline.model import ChildTurn
from alphalab.runtime._pipeline.model import ContextFactory as ContextFactory
from alphalab.runtime._pipeline.model import ExecutionPipelineConfig as ExecutionPipelineConfig
from alphalab.runtime._pipeline.model import ExecutionPipelineResult as ExecutionPipelineResult
from alphalab.runtime._pipeline.model import ExecutionPipelineState as ExecutionPipelineState
from alphalab.runtime._pipeline.model import ExecutionRouting as ExecutionRouting
from alphalab.runtime._pipeline.model import JudgedAt as JudgedAt
from alphalab.runtime._pipeline.model import MarginHolding as MarginHolding
from alphalab.runtime._pipeline.model import MarginPosition as MarginPosition
from alphalab.runtime._pipeline.model import OnFailure as OnFailure
from alphalab.runtime._pipeline.model import PackagesAtVenue as PackagesAtVenue
from alphalab.runtime._pipeline.model import SettlementRefusal as SettlementRefusal
from alphalab.runtime._pipeline.model import UnpricedAsset as UnpricedAsset
from alphalab.runtime._pipeline.model import UnpricedReason as UnpricedReason
from alphalab.runtime._pipeline.packages import _packages_working as _packages_working
from alphalab.runtime._pipeline.packages import _work_packages
from alphalab.runtime._pipeline.queues import _as_met as _as_met
from alphalab.runtime._pipeline.queues import _close_alone as _close_alone
from alphalab.runtime._pipeline.queues import _orders_shown as _orders_shown
from alphalab.runtime._pipeline.queues import _queue_after_step, _require_change
from alphalab.runtime._pipeline.queues import _queue_observation as _queue_observation
from alphalab.runtime._pipeline.queues import _Reached as _Reached
from alphalab.runtime._pipeline.queues import _recorded_orders as _recorded_orders
from alphalab.runtime._pipeline.queues import _share_out as _share_out
from alphalab.runtime._pipeline.records import (
    _about,
    _after_book_change,
    _event_payload,
    _exchanged_part,
    _market_price,
    _portfolio_snapshot,
    _units_exchanged,
)
from alphalab.runtime._pipeline.records import (
    _market_prices_with_event as _market_prices_with_event,
)
from alphalab.runtime._pipeline.records import _settlement_refusal as _settlement_refusal
from alphalab.runtime._pipeline.records import price_refusal as price_refusal
from alphalab.runtime._pipeline.reports import (
    _apply_reports,
    _execute_order,
    _record_venue_execution,
    _require_traded_currency,
    _terminate_order,
)
from alphalab.runtime._pipeline.reports import _instruction as _instruction
from alphalab.runtime._pipeline.reports import (
    _require_settlement_currency as _require_settlement_currency,
)
from alphalab.runtime._pipeline.resized import _resized
from alphalab.runtime._pipeline.retention import retained as retained
from alphalab.runtime._pipeline.risk_checks import _bucket_exposures as _bucket_exposures
from alphalab.runtime._pipeline.risk_checks import _grouped_book as _grouped_book
from alphalab.runtime._pipeline.risk_checks import _kept_bucket_gross as _kept_bucket_gross
from alphalab.runtime._pipeline.risk_checks import _release_if_terminal as _release_if_terminal
from alphalab.runtime._pipeline.risk_sync import _risk_exposure as _risk_exposure
from alphalab.runtime._pipeline.risk_sync import _sync_risk_from_portfolio
from alphalab.runtime._pipeline.routing import _allocate, _route_requests, _step_result
from alphalab.runtime._pipeline.routing import _instrument_grid as _instrument_grid
from alphalab.runtime._pipeline.shared import (
    _sharing,
    _shown_anew,
    _split_taken,
    _taken_already,
)
from alphalab.runtime._pipeline.signals import _published, _with_what_is_published, _woken
from alphalab.runtime._pipeline.strategy_results import (
    _with_what_a_fixing_paid,
    _with_what_it_earned,
    _with_what_it_paid,
    _with_what_it_was_exchanged_for,
)
from alphalab.runtime._pipeline.values import _decide_fill, _in_budget_currency, _whole_units
from alphalab.runtime._pipeline.values import _settlement_currency_for as _settlement_currency_for
from alphalab.runtime._pipeline.venue_rules import _locked, _short_waits
from alphalab.runtime._pipeline.venues import _missed_open as _missed_open
from alphalab.runtime._pipeline.venues import (
    _resting_fill_price,
    _within_limit,
    _within_queue,
)
from alphalab.runtime._pipeline.working import (
    _fill_taken,
    _offered,
    _shown_to,
    _taker_price,
)
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.strategy.engine import StrategyEngine
from alphalab.strategy.events import (
    HoldersRecorded,
    Intent,
    ObservationReceived,
    SliceClosed,
    StrategyInboundEvent,
    TermsAnnounced,
    TimerEvent,
)
from alphalab.strategy.protocol import (
    defines_on_slice,
)
from alphalab.strategy.state import RuntimeState as StrategyRuntimeState
from alphalab.strategy.state import StrategyStatus
from alphalab.strategy.subscription import Topic

#: The terminal outcomes a caller may report for an order that never completed.
#:
#: Deliberately the three :class:`~alphalab.core.enums.OrderStatus` members that
#: end an order without it trading, and not
#: :class:`~alphalab.execution.fill.FillStatus`: a venue reporting that an order
#: is dead is describing the *order*, not a fill it did not make. ``FILLED`` and
#: ``PARTIALLY_FILLED`` are reached by applying an execution report, never by
#: assertion, which is why they are not here.
_TERMINAL_OUTCOMES = (OrderStatus.CANCELLED, OrderStatus.REJECTED, OrderStatus.EXPIRED)


def _require_one_account_currency(config: ExecutionPipelineConfig) -> None:
    """Refuse a configuration that names two account currencies.

    ``ExecutionPipelineConfig.currency`` funds the cash ledger and denominates
    every fill; ``Account.base_currency`` is what
    :func:`_sync_risk_from_portfolio` and
    :class:`~alphalab.portfolio.nav.NAVCalculator` read. Two fields, one role --
    and until v2.8 nothing checked that they agreed.

    When they disagree the run does not fail; it goes quiet. Cash is deposited
    under ``config.currency``, so ``cash.balance(account.base_currency)`` is
    zero, so ``risk.cash``, ``buying_power``, ``current_nav`` and ``peak_nav``
    are all zero. ``check_buying_power`` then refuses every order, while
    ``check_leverage`` returns early on a non-positive NAV and ``check_margin``
    passes vacuously against zero available margin. The run produces no fills,
    reports its full starting equity, and two risk limits silently stop
    checking.

    Comparison is exact: no ``strip``, no ``upper``.
    :class:`~alphalab.portfolio.cash.CashLedger` keys balances by the string it
    is given, so ``"usd"`` and ``"USD"`` are already two separate balances --
    normalizing here would let the check pass while the ledger still split.

    Raises:
        RuntimeValidationError: If the two currencies differ.
    """

    if config.currency != config.account.base_currency:
        raise RuntimeValidationError(
            f"ExecutionPipelineConfig.currency is {config.currency!r} and "
            f"Account.base_currency is {config.account.base_currency!r}. These name "
            "one thing -- the account's settlement currency -- and must agree. "
            "Cash would be funded in "
            f"{config.currency!r} while risk read {config.account.base_currency!r}, "
            "leaving buying power and NAV at zero: every order would be rejected, "
            "the leverage and margin checks would stop checking, and the run would "
            "report its full starting equity while producing no fills."
        )


def _require_classifiable(config: ExecutionPipelineConfig) -> None:
    """Refuse classification limits a run could never apply (ledger OFE-001).

    A bucket is read from the instrument registry. A run that declares a limit
    on one and no registry would leave every instrument unclassified, and the
    limit would bind nothing -- silently. Refused here instead, where the
    configuration is judged, and on restore, which replays this.
    """

    limited = config.risk_limits.classification
    if limited and config.instruments is None:
        dimensions = sorted({limit.dimension for limit in limited})
        raise RuntimeValidationError(
            f"The risk limits bound {', '.join(dimensions)} buckets, and the run declares no "
            "instrument registry to read an instrument's classification from; configure one "
            "with ExecutionPipelineConfig.instruments."
        )


def _require_instruments_limited(config: ExecutionPipelineConfig) -> None:
    """Refuse a limit that would bind nothing (v4.5, ADR-0105, ADR-0123).

    A limit on an identifier the registry holds no instrument under is a mistyped name, and
    the instrument it was meant for would trade past it with nothing said. A run that
    declares no registry cannot say, and is not asked. Nor is an account's own currency limited.
    """

    own = config.account.base_currency
    if any(each.currency == own for each in config.risk_limits.currencies):
        raise RuntimeValidationError(
            f"The risk limits bound what the account may have of {own}, which is its own "
            "currency: what it has of the others is measured in it."
        )
    limited, registry = config.risk_limits.instruments, config.instruments
    if not limited or registry is None:
        return
    unknown = [each.asset_id for each in limited if registry.record_for(each.asset_id) is None]
    if unknown:
        raise RuntimeValidationError(
            f"The risk limits bound {', '.join(unknown)}, and the run's instrument registry holds "
            "no such instrument: the limit would never be asked."
        )


def _require_run_by_its_members(config: ExecutionPipelineConfig, held: Iterable[str]) -> None:
    """Refuse a budget divided by, or among, strategies the run does not hold (ADR-0096).

    Under an allocator ``strategy_budgets`` says who the members are. A name in it
    that no strategy answers to would be given capital nobody trades, and the
    strategy it was meant for would be sized against the whole account; an
    allocator nobody answers to would leave the starting amounts in force for the
    run, with nothing said. A budget that names no allocator is not asked.
    """

    budget = config.budget
    if not budget.allocator:
        return
    strategies = set(held)
    missing = sorted({budget.allocator, *budget.strategy_budgets} - strategies)
    if missing:
        raise RuntimeValidationError(
            f"The budget's capital is divided by {budget.allocator!r} among "
            f"{sorted(budget.strategy_budgets)}, and the run holds no strategy named {missing}: "
            f"it holds {sorted(strategies)}."
        )


def _require_settleable_budget(config: ExecutionPipelineConfig) -> None:
    """Refuse a capital budget this pipeline cannot price.

    The third of the four blockers ADR-0033 decision 13 named: "allocation sizes
    against a capital budget in one currency". Two rules, and the asymmetry
    between them is the point.

    A **single-currency** pipeline accepts a budget that names no currency,
    because there is exactly one currency in play and the budget is therefore in
    it by determination rather than by assumption. Requiring the string there
    would break every existing caller to state something already known.

    A **multi-currency** pipeline refuses one. Its sizing compares a notional
    computed from an instrument's own price against the budget, and with two
    settlement currencies in play that comparison is meaningless unless the
    budget says which one it is in. An unstated budget is not "probably the
    reporting currency" -- it is a figure nobody can price, and sizing against
    it would produce orders whose size nothing could justify.

    Either way, a budget naming a currency the pipeline does not settle is
    refused. That catches a transposed configuration -- a EUR budget handed to a
    USD pipeline -- which a default would have silently accepted.

    Raises:
        RuntimeValidationError: On either failure. Deliberately the same class
            :func:`_require_one_account_currency` raises: one category of fault
            -- a call into the pipeline whose currencies do not agree -- gets one
            name.
    """

    budget = config.budget
    permitted = config.settlement_currencies

    if budget.states_currency:
        if budget.currency not in permitted:
            settles = ", ".join(repr(each) for each in sorted(permitted))
            raise RuntimeValidationError(
                f"CapitalBudget.currency is {budget.currency!r} and this pipeline "
                f"settles in {settles}. Allocation would size every order against a "
                "capital figure in a currency no fill can ever be denominated in, so "
                "no order it produced could be checked against it. State the budget "
                "in a currency this pipeline settles, or add "
                f"{budget.currency!r} to ExecutionPipelineConfig.also_settles."
            )
        return

    if config.is_multi_currency:
        settles = ", ".join(repr(each) for each in sorted(permitted))
        raise RuntimeValidationError(
            f"This pipeline settles in {settles} and its CapitalBudget names no "
            "currency. With one settlement currency a budget's currency is "
            "determined and need not be stated; with two it is not, and sizing an "
            "order against a capital figure in no currency is the defect ADR-0020 "
            "removed from valuation. Set CapitalBudget.currency -- "
            "budget.in_currency(...) relabels an existing one without converting it."
        )


#: The fill policy a step uses when it is given none: one frozen value rather than
#: one built on every event (v4.3, WS-15).
_FULL_FILL: Final = StaticFill(FillStatus.FULL_FILL, None)


def _at_the_markets_prices(
    state: ExecutionPipelineState, at: float, rates: FxRates
) -> ExecutionPipelineState:
    """What an instant's last orders left in the book, marked at the market (V45-F84).

    A position a fill priced is worth what the fill paid until the run's next record, which for
    the last of an instant is the next instant's. An order filled at a bar's open was worth the
    open at the bar's close: an account of one instrument never had the move of a day it traded
    on until the day after.
    """

    if not state.portfolio.pending_marks:
        return state
    portfolio = PortfolioEngine.mark_changed(state.portfolio, state.market_prices, at, None)
    snapshot = _portfolio_snapshot(portfolio, state.config.currency, at, rates)
    return evolve(
        state, portfolio=portfolio, portfolio_snapshots=state.portfolio_snapshots.append(snapshot)
    )


def _judged(
    state: ExecutionPipelineState,
    last: MarketEvent,
    context_factory: ContextFactory,
    rates: FxRates,
    policy: FillPolicy,
) -> tuple[ExecutionPipelineState, tuple[Intent, ...], tuple[OMSOrder, ...]]:
    """The account held to its margin and its limits, now that the whole instant is in (ADR-0127).

    What a step does at its end in a run that judges at every record: what the account is worth
    is taken, FX dealers call for what they are owed (ADR-0085), the margin is read and called
    (FUT-017), and a strategy whose resting order made way for a forced trade is told. It is
    worth what the market's last prices make it, and not what its orders filled at.
    """

    at = last.timestamp
    state = _at_the_markets_prices(state, at, rates)
    risk = _sync_risk_from_portfolio(
        evolve(state.risk, instant_open=False),
        state.portfolio,
        state.config.instruments,
        rates,
        as_of=at,
    )
    current = evolve(state, risk=risk)
    if state.config.instruments is None:
        return evolve(current, id_position=id_position_after(current.id_position)), (), ()
    asked_for, records = current.allocation.contributions, len(current.trade_records)
    current, offset = _fx_margin_calls(current, last, rates)
    current, liquidation = _margin_call(current, last, rates)
    routed = offset.then(liquidation)
    answered: tuple[Intent, ...] = ()
    if routed.withdrawn:
        current, answered, _, told = _deliver_feedback(
            current,
            last,
            context_factory,
            current.market_prices,
            rates,
            policy,
            routed=_Routed(orders=routed.withdrawn),
            requests=(),
            contributions_before=asked_for,
            records_before=records,
            at=at,
        )
        current = _instructed_at_the_end(current, answered, at, rates)
        routed = routed.then(told)
    current = evolve(current, id_position=id_position_after(current.id_position))
    return current, answered, routed.orders


class ExecutionPipeline:
    """Pure functional facade for the real AlphaLab execution path.

    Every entry point runs in
    :data:`~alphalab.common.arithmetic.ACCOUNTING_CONTEXT`, whatever the calling
    thread's decimal context (ledger ACC-004), and so does everything it calls
    -- the strategies it dispatches to included, so a run is a function of its
    inputs and never of the thread it is played on. A strategy that wants other
    arithmetic says so with its own ``decimal.localcontext``. Until v3.11 each
    engine was pinned but the pipeline's own arithmetic was not: a sale's signed
    quantity was negated in the caller's context, which rounds a ``Decimal``, so
    under a precision of five a sale of 185.295944 was booked as 185.30.
    """

    @staticmethod
    @in_accounting_context
    def initialize(
        config: ExecutionPipelineConfig,
        strategy_state: StrategyRuntimeState,
        timestamp: float,
    ) -> ExecutionPipelineState:
        """Create a fresh composite pipeline state.

        Raises:
            RuntimeValidationError: If ``config.currency`` and
                ``config.account.base_currency`` disagree, or the risk limits
                bound classification buckets with no instrument registry to
                read them from; if the account states a margin agreement on
                its FX forwards that this run could not keep (v4.4, ADR-0085);
                or if the budget names an allocator and the run holds no
                strategy of that name, or of a member's (v4.4, ADR-0096).
                The checks run before the portfolio exists, so nothing is funded
                against a refused configuration.
        """

        _require_one_account_currency(config)
        _require_settleable_budget(config)
        _require_classifiable(config)
        _require_instruments_limited(config)
        _require_marginable(config)
        _require_run_by_its_members(config, strategy_state.strategies)

        portfolio = _grouped_book(PortfolioState(account=config.account), config)
        portfolio = PortfolioEngine.apply_deposit(
            portfolio, config.starting_cash, config.currency, timestamp
        )
        # No rates here, deliberately: a freshly funded book holds one currency
        # -- the deposit above is in ``config.currency`` and there are no
        # positions -- so nothing is convertible and nothing needs converting.
        risk = _sync_risk_from_portfolio(
            RiskEngine.reset(config.risk_limits), portfolio, config.instruments, as_of=timestamp
        )
        snapshot = _portfolio_snapshot(portfolio, config.currency, timestamp)

        return ExecutionPipelineState(
            config=config,
            market=MarketEngine.reset(),
            strategy=strategy_state,
            allocation=AllocationEngine.initialize(config.budget),
            risk=risk,
            oms=OMSState(),
            execution=ExecutionState(),
            portfolio=portfolio,
            analytics=AnalyticsEngine.initialize(),
            portfolio_snapshots=AppendOnlyLog((snapshot,)),
            # Funding the portfolio mints identifiers, so a state is never handed
            # back without saying where the stream stands.
            id_position=current_id_position(),
        )

    @staticmethod
    @in_accounting_context
    def fund(
        state: ExecutionPipelineState,
        amount: Decimal,
        currency: str,
        timestamp: float,
        rates: FxRates = NO_RATES,
    ) -> ExecutionPipelineState:
        """Deposit cash in a currency this pipeline settles, and resync risk.

        :meth:`initialize` funds ``config.currency`` with ``starting_cash`` and
        nothing else, which is complete for a single-currency pipeline and is
        not for one that settles two: a fill denominated in EUR debits the EUR
        balance, and a run with no EUR cash is refused by
        :class:`~alphalab.portfolio.exceptions.InsufficientFundsError`. That
        refusal is correct -- an account cannot spend money it does not hold --
        and this is how the money gets there.

        Deliberately **not** a config field. How much of each currency an account
        holds, and when, is an operational fact that changes during a run; a
        ``Mapping[str, Decimal]`` on ``ExecutionPipelineConfig`` would freeze one
        answer for the whole of it and would be wrong the first time a desk wired
        more in.

        ``rates`` is only read when the resulting book is mixed, which is when
        risk has to express two currencies as one NAV.

        Raises:
            RuntimeValidationError: If ``currency`` is not one this pipeline
                settles. Funding a currency no fill can be denominated in puts
                cash in the book that nothing can spend and every valuation must
                then convert.
        """

        permitted = state.config.settlement_currencies
        if currency not in permitted:
            settles = ", ".join(repr(each) for each in sorted(permitted))
            raise RuntimeValidationError(
                f"This pipeline settles in {settles} and cannot be funded in "
                f"{currency!r}. Cash in a currency no fill can be denominated in is "
                "capital nothing can spend, and every valuation of the book would "
                f"have to convert it. Add {currency!r} to "
                "ExecutionPipelineConfig.also_settles if this pipeline is meant to "
                "trade it."
            )

        portfolio = PortfolioEngine.apply_deposit(state.portfolio, amount, currency, timestamp)
        risk = _sync_risk_from_portfolio(
            state.risk, portfolio, state.config.instruments, rates, as_of=timestamp
        )
        return evolve(
            state,
            portfolio=portfolio,
            risk=risk,
            id_position=id_position_after(state.id_position),
        )

    @staticmethod
    @in_accounting_context
    def convert_cash(
        state: ExecutionPipelineState,
        amount: Decimal,
        from_currency: str,
        to_currency: str,
        rates: FxRates,
        timestamp: float,
    ) -> tuple[ExecutionPipelineState, FxConversion]:
        """Fund one settlement currency out of another, at a supplied rate.

        The settlement-level counterpart to the valuation-level conversion v2.16
        added: this moves *actual cash* between balances rather than expressing
        one figure in another currency. Delegates to
        :meth:`~alphalab.portfolio.engine.PortfolioEngine.convert_cash`, which
        records the rate, its ``as_of`` and its source on a
        :class:`~alphalab.portfolio.events.CashConverted` event -- so the
        conversion stays attributable after the fact.

        **There is no implicit version of this.** No fill converts cash to cover
        itself, and no shortfall is silently financed: a run that settles a
        currency it has not funded is refused. Auto-conversion would mean
        applying a rate nobody asked for to money that already moved, which is
        exactly the "invented figure that looks authoritative" ADR-0020 refuses.

        Raises:
            RuntimeValidationError: If either currency is not one this pipeline
                settles.
            InvalidTransactionError: If the amount is not positive or the two
                currencies are the same.
            InsufficientFundsError: If ``from_currency`` cannot cover it.
            MissingRateError: If no rate covers the pair.
            StaleRateError: If the only rate for the pair is too old.
        """

        permitted = state.config.settlement_currencies
        unsettled = [c for c in (from_currency, to_currency) if c not in permitted]
        if unsettled:
            settles = ", ".join(repr(each) for each in sorted(permitted))
            raise RuntimeValidationError(
                f"This pipeline settles in {settles}, and a conversion between "
                f"{from_currency!r} and {to_currency!r} names {unsettled} which it "
                "does not. Both sides of a settlement conversion must be currencies "
                "this pipeline can hold and spend."
            )

        portfolio, conversion = PortfolioEngine.convert_cash(
            state.portfolio,
            amount,
            from_currency,
            to_currency,
            rates,
            timestamp,
            # Cash a pair's line, or margin, owes only later is there to convert.
            financed=_spends_what_is_owed(state, from_currency, amount, timestamp, timestamp),
        )
        risk = _sync_risk_from_portfolio(
            state.risk, portfolio, state.config.instruments, rates, as_of=timestamp
        )
        converted = evolve(
            state,
            portfolio=portfolio,
            risk=risk,
            id_position=id_position_after(state.id_position),
        )
        return converted, conversion

    @staticmethod
    @in_accounting_context
    def process_quote(
        state: ExecutionPipelineState,
        quote: Quote,
        context_factory: ContextFactory,
        fill_status: FillStatus = FillStatus.FULL_FILL,
        fill_quantity: Decimal | None = None,
        fill_policy: FillPolicy | None = None,
        rates: FxRates = NO_RATES,
    ) -> ExecutionPipelineResult:
        """Publish a quote and process the resulting market event."""

        market = MarketEngine.publish_quote(state.market, quote)
        event = market.events[-1]
        # In this transition's context, which nothing has changed (TD-137).
        return _process_market_event(
            evolve(state, market=market),
            event,
            context_factory,
            fill_status,
            fill_quantity,
            fill_policy,
            rates,
        )

    @staticmethod
    def publish_record(market: MarketState, record: MarketRecord) -> MarketState:
        """Publish one market record to the market engine.

        The record's payload decides which publication it is; nothing else in
        the path needs to know which kind of input drove an event.
        """

        payload = record.payload
        if isinstance(payload, Quote):
            return MarketEngine.publish_quote(market, payload)
        if isinstance(payload, Bar):
            return MarketEngine.publish_bar(market, payload)
        if isinstance(payload, Tick):
            return MarketEngine.publish_tick(market, payload)
        if isinstance(payload, DEPTH_INPUTS):
            # v4.3 (ADR-0070): replayed into the asset's book; a book with both
            # sides publishes the quote at its top, carrying the book.
            return MarketEngine.publish_depth(market, payload)
        raise UnsupportedRecordError(
            f"Record {record.event_id} carries an unsupported market input: "
            f"{type(payload).__name__}"
        )

    @staticmethod
    @in_accounting_context
    def process_record(
        state: ExecutionPipelineState,
        record: MarketRecord,
        context_factory: ContextFactory,
        fill_policy: FillPolicy | None = None,
        rates: FxRates = NO_RATES,
        *,
        queue: QueueBook | None = None,
    ) -> ExecutionPipelineResult:
        """Move one market record through the whole execution path.

        This is *the* canonical step, and every environment takes it: a
        backtest walking a dataset, a replay driven by its cursor, a paper run
        reading a live source, and a live session -- see
        :mod:`alphalab.runtime.session`. They differ in where the record came
        from and in where an accepted order executes, and in nothing else.
        Sharing this function is what makes that a structural guarantee rather
        than a convention four call sites have to keep.
        """

        market = ExecutionPipeline.publish_record(state.market, record)
        payload = record.payload
        # In this transition's context, which nothing has changed (TD-137).
        return _process_market_event(
            evolve(state, market=market),
            market.events[-1],
            context_factory,
            fill_policy=fill_policy,
            rates=rates,
            queue=queue,
            before=state.market,
            change=payload if isinstance(payload, DepthOrderEvent) else None,
        )

    @staticmethod
    @in_accounting_context
    def process_market_event(
        state: ExecutionPipelineState,
        event: MarketEvent,
        context_factory: ContextFactory,
        fill_status: FillStatus = FillStatus.FULL_FILL,
        fill_quantity: Decimal | None = None,
        fill_policy: FillPolicy | None = None,
        rates: FxRates = NO_RATES,
        *,
        queue: QueueBook | None = None,
        before: MarketState | None = None,
        change: DepthOrderEvent | None = None,
    ) -> ExecutionPipelineResult:
        """Route one market event through strategy, order, execution, and portfolio.

        Order of operations, and why:

        1. The event's price updates the known market prices.
        2. Open positions are marked to market at those prices, so unrealized
           P&L and NAV reflect the market as of this event *before* anything is
           decided on it, and the risk state is resynced from the marked book so
           risk evaluates against the current valuation.
           The strategy *does* see that marked portfolio, as of v2.10: its
           context is the caller's ``context_factory`` result with the
           pipeline-owned fields overlaid from the marked locals below, never
           from ``state.portfolio`` or ``state.risk``, which are still the
           pre-mark values. See :func:`_populate_context` and ADR-0026.
           Allocation still sizes from market prices and its capital budget,
           not from the portfolio.
        3. Strategy, allocation, risk, OMS, execution and portfolio run.
        4. One portfolio snapshot is recorded for the event, after every fill
           it produced has been applied.

        ``fill_policy`` decides each order's execution outcome from the
        liquidity the event showed, and takes precedence over ``fill_status`` /
        ``fill_quantity``, which apply one fixed outcome to every order. Passing
        neither fills every order in full, as it always has.

        ``rates`` is the FX table any conversion this step performs must use, and it
        defaults to the empty one -- so a single-currency run behaves exactly as
        it did and a multi-currency one refuses rather than guesses. It is a
        **parameter and not configuration** for the reason ADR-0033 decision 13
        gave: a quote is time-varying data, fixing one for a whole run would be
        wrong for a live session, and putting it on ``ExecutionPipelineConfig``
        would move ``PIPELINE_SNAPSHOT_SCHEMA``. It is not on
        ``ExecutionPipelineState`` either, which ADR-0030 fixes at sixteen
        fields because every one of them is paid eleven times per record.

        ``queue`` (v4.1.1, ledger FUT-011) is the run's
        :class:`~alphalab.execution.queue.QueueBook`, a parameter for the same
        reasons. With one, a simulated resting limit order working in the
        event's asset -- a limit order, or a triggered stop-limit, that is not
        immediate and not an auction order -- fills at this event only as far as
        its queue model allows, the fill policy deciding within that; an order
        the step leaves resting joins its queue at this event; and the book that
        comes back on the result holds only orders still working. Without one
        nothing changes.

        ``before`` (v4.4) is the market as it stood before the event, which
        :meth:`process_record` gives. A bar that opened before an order was in
        the market gives the order its close alone, and a bar opened no earlier
        than its asset's last bar of the same interval, which ``before`` holds.
        Without it, ``state.market`` is read; when that already holds the bar,
        the bar is taken to be as long as its interval.

        ``change`` (v4.4, ADR-0087) is the order-by-order record the event was
        made from, which :meth:`process_record` gives with ``before``. A queue
        model that reads a feed's orders is told by the two what became of the
        order it names, and an event of such a feed without them is refused under
        one. No other run reads it.

        Raises:
            RuntimeValidationError: As said above.
        """

        if state.config.instruments is not None:
            state = _in_effect(state, event.timestamp)
        refusal = price_refusal(state, _event_payload(event))
        if refusal is not None:
            raise MarketValidationError(refusal)
        if queue is not None and (change is None or before is None):
            _require_change(queue, state, event)
        update = _market_price(event)
        market_prices = _market_prices_with_event(state.market_prices, update)
        # One event moves at most one price, so the book re-marks that asset and
        # the positions a fill priced since, not every position it holds (PRF-001).
        # Marked and resynced before any strategy, context factory or fill policy
        # has run in this step, so in this transition's own context: what a fresh
        # copy of it would compute (v4.3, WS-15, TD-137).
        portfolio = _mark_changed(
            state.portfolio,
            market_prices,
            event.timestamp,
            update[0] if update is not None else None,
        )
        whole = state.config.judged_at is JudgedAt.EACH_RECORD
        risk = _sync_risk_from_portfolio(
            # More of the instant may follow, and is judged with it (ADR-0127).
            state.risk
            if whole or state.risk.instant_open
            else evolve(state.risk, instant_open=True),
            portfolio,
            state.config.instruments,
            rates,
            as_of=event.timestamp,
            context_kept=True,
        )
        policy: FillPolicy
        if fill_policy is not None:
            policy = fill_policy
        elif fill_status is FillStatus.FULL_FILL and fill_quantity is None:
            policy = _FULL_FILL
        else:
            policy = StaticFill(fill_status, fill_quantity)
        if state.execution.walked is not None or getattr(policy, "walk", None) is not None:
            # What the event says of its instrument's displayed book, before any
            # order meets it (ADR-0086).
            state = _book_met(state, event)
        # Nothing has been taken of what the event shows (V45-F10).
        state = _shown_anew(_sharing(state, policy), event)
        current = evolve(state, market_prices=market_prices, portfolio=portfolio, risk=risk)
        if state.config.latency_pricing is LatencyPricing.POST_LATENCY_EVENT:
            current = _on_their_way(current, event)

        # What the step starts from, kept for the feedback it delivers at its end:
        # who asked for each order (the ledger retires an order's entry when it
        # goes terminal) and where this step's trade records begin. Both are
        # persistent values, so keeping them costs a reference.
        contributions_before = current.allocation.contributions
        records_before = len(current.trade_records)

        # The orders an earlier event left working in this asset are worked now,
        # at this event's price, and before the strategy is dispatched -- so it
        # decides on a book that includes what they did (EXE-001). Under
        # NEXT_EVENT or NEXT_OPEN every simulated order is one; under SAME_EVENT only an order
        # that rests: one a strategy placed from a fill or an order event
        # (EXE-005), which fills at its asset's next event, or one its latency
        # keeps from the market (POST_LATENCY_EVENT, ADR-0060).
        earlier = _NO_ROUTING
        if (
            update is not None
            and state.config.routing.simulates(None)
            and (current.oms.working_orders_for(update[0]) or _auctions_declared(current))
        ):
            # With auctions declared, every first event after one is recorded,
            # orders working or not (FUT-033).
            current, earlier, queue = _fill_working_orders(
                current,
                event,
                update[0],
                policy,
                rates,
                queue,
                state.market if before is None else before,
                change,
            )
        elif (
            update is None
            and queue is not None
            and change is not None
            and before is not None
            and state.config.routing is ExecutionRouting.SIMULATED
            and reads_orders(queue.model)
            and current.oms.working_orders_for(change.asset_id)
        ):
            # A book with an empty side prices nothing, so it gives no order a turn;
            # what its orders met of the run's, an order-by-order feed still says.
            current, earlier, queue = _fill_met_orders(
                current, event, change.asset_id, policy, rates, queue, before, change
            )
        # Every order still working in the asset now has had its turn. What the step
        # places from here on is told from them by being none of them (FUT-011).
        resting = (
            None if queue is None or update is None else current.oms.working_by_asset.get(update[0])
        )

        # Assembled from the marked state above, after marking, after the risk
        # resync and after any working order filled, and before dispatch. The
        # order is the guarantee: reading ``state.portfolio`` here would show the
        # strategy a book marked at the previous event's prices while risk
        # evaluated its order against these.
        populated = _populate_context(context_factory, current, rates, event.timestamp)
        if current.allocation.budget.allocator:
            # The strategy that divides the capital is asked first, and what it sets
            # is what every other reads and is sized against (ADR-0096).
            current, intents, pending = _asked_in_turn(current, event, populated, event.timestamp)
            strategy = current.strategy
        else:
            strategy, intents = StrategyEngine.process_event(
                state.strategy, event, populated, event.timestamp
            )
            pending = intents
        instructed = bool(pending) and _instructs(pending)
        if instructed:
            current, ordered, amended = _instructions_requested(
                evolve(current, strategy=strategy),
                pending,
                event.timestamp,
                event=event,
                policy=policy,
                rates=rates,
            )
            allocation, requests, declined = _allocate(
                current, ordered, market_prices, rates, event.timestamp
            )
            current = evolve(current, allocation=allocation)
        else:
            # Nothing asked, or nothing but orders (v4.3, WS-15): for a batch with
            # no instruction _instructions_requested cancels, amends and packages
            # nothing, and passes the batch on. Allocation reads nothing of the
            # strategies' state, so the strategies and the allocation are taken in
            # one state, not two (TD-140 for an empty batch, TD-145 for orders).
            ordered, amended = pending, _NO_ROUTING
            allocation, requests, declined = _allocate(
                current, ordered, market_prices, rates, event.timestamp
            )
            current = evolve(current, strategy=strategy, allocation=allocation)
        if ordered:
            current, routed = _route_requests(current, event, ordered, requests, policy, rates)
            if declined:
                # What allocation made no request of is told as what risk refused is
                # (v4.4, ADR-0098): its strategy asked for the one as for the other.
                routed = routed.then(_Routed(refused=declined))
        else:
            # An empty batch sizes no request -- allocation records only that it
            # started -- and routing nothing records no unpriced asset and routes
            # nothing (v4.3, WS-15). A batch whose every intent was refused is
            # routed as ever: an unpriced one is recorded there.
            routed = _NO_ROUTING
        placed = () if queue is None else (*amended.orders, *routed.orders)
        if earlier is not _NO_ROUTING or amended is not _NO_ROUTING:
            routed = earlier.then(amended).then(routed)

        # The step's feedback: every fill, and what became of every order and
        # request, to the strategies that asked for them (EXE-005).
        current, feedback_intents, feedback_requests, feedback = _deliver_feedback(
            current,
            event,
            context_factory,
            market_prices,
            rates,
            policy,
            routed=routed,
            requests=requests,
            contributions_before=contributions_before,
            records_before=records_before,
        )
        asked = (*intents, *feedback_intents) if feedback_intents else intents
        if instructed or (feedback_intents and _instructs(feedback_intents)):
            # A strategy's exercise instructions take effect at the end of the step
            # that asked for them, at its instant (FUT-014), and a holder's elections
            # are recorded for their actions (FUT-024). Where nothing was asked but
            # orders, neither changes the state, and neither is called (v4.3, WS-15).
            current = _instructed_at_the_end(current, asked, event.timestamp, rates)
        asked_for = current.allocation.contributions
        # What a strategy that has stopped has is withdrawn and closed, where the run says to
        # (ADR-0132).
        current, closing = _closing_what_failed(current, event, rates)
        routed = routed.then(closing)
        if state.config.instruments is not None:
            # A recalled short past its buy-in deadline is covered (FUT-022), what
            # FX dealers call for is posted (ADR-0085), and then the account's margin
            # is read, after everything the step did (FUT-017). All of it is of an
            # instrument the run declares: one that declares none has none to be asked
            # about, nor a dealer (_require_marginable).
            current, bought_in = _buy_ins(current, event, rates)
            routed = routed.then(bought_in)
            if whole:
                current, offset = _fx_margin_calls(current, event, rates)
                current, liquidation = _margin_call(current, event, rates)
                routed = routed.then(offset).then(liquidation)
            # An NDF no fixing was booked for by its value date stops the run (ADR-0067).
            _require_ndfs_fixed(current, event.timestamp)
        if routed.withdrawn:
            # A strategy whose resting order made way for a forced trade is told, and
            # may ask for another on what it still holds (V44-F54).
            current, answered, more_requests, told = _deliver_feedback(
                current,
                event,
                context_factory,
                market_prices,
                rates,
                policy,
                routed=_Routed(orders=routed.withdrawn),
                requests=(),
                contributions_before=asked_for,
                records_before=len(current.trade_records),
            )
            current = _instructed_at_the_end(current, answered, event.timestamp, rates)
            asked = (*asked, *answered)
            feedback_requests = (*feedback_requests, *more_requests)
            feedback = feedback.then(told)
        if asked and _instructs(asked):
            # What the strategies published is told once everything else is done (ADR-0109).
            current, told_of, rested = _published(
                current, asked, event, context_factory, rates, event.timestamp
            )
            asked = (*asked, *told_of)
            feedback = feedback.then(_Routed(orders=rested))
        if queue is not None:
            queue = _queue_after_step(queue, current, event, update, resting, placed)
        return _step_result(
            current,
            event,
            asked,
            (*requests, *feedback_requests),
            routed.then(feedback),
            rates,
            queue,
        )

    @staticmethod
    @in_accounting_context
    def apply_execution_report(
        state: ExecutionPipelineState,
        order: OMSOrder,
        report: ExecutionReport,
        rates: FxRates = NO_RATES,
        *,
        child_id: str = "",
    ) -> tuple[ExecutionPipelineState, tuple[CoreFill, ...], tuple[CoreTrade, ...]]:
        """Apply one execution report that did not come from the simulator.

        This is the seam a real venue arrives through. A fill reported by a
        broker is turned into an :class:`~alphalab.execution.report.ExecutionReport`
        by :mod:`alphalab.runtime.broker_routing` and then applied *here* -- by
        the same function a simulated fill goes through, so the OMS transition,
        the portfolio accounting, the allocation reconciliation and the
        analytics trade record are identical whether the fill was simulated or
        real. Duplicating that logic for live trading is precisely the mistake
        this method exists to prevent.

        Applying a report is **idempotent in its** ``execution_id``. A venue
        redelivers fills after a reconnect, delivers them out of order, and
        delivers them again for orders it is unsure about;
        :mod:`alphalab.broker.reconciliation` calls that "the normal behaviour of
        a network" and answers a repeated ``execution_id`` with a no-op rather
        than an error, "because a reconnect makes it routine". Until v2.9 this
        method did not, and it could not: it applied the economics without ever
        recording the report, so :class:`~alphalab.execution.state.ExecutionState`
        -- whose ``reports`` map is keyed by execution id and is exactly the
        ledger such a check reads -- stayed empty on this path while a simulated
        fill populated it. One report delivered twice therefore charged cash
        twice and doubled the position. A full fill was caught incidentally,
        because the second application asked the OMS to fill an order already
        ``FILLED``; a *partial* fill was not caught at all, and simply applied
        again.

        The identity is the ``execution_id`` and nothing else. Two reports that
        agree on order, price, quantity and timestamp but differ in
        ``execution_id`` are two executions and both apply -- which is what a
        legitimate sequence of partial fills looks like.

        The simulated path needs no such guard and does not get one: its reports
        are recorded by :meth:`~alphalab.execution.engine.ExecutionEngine.simulate`
        before the economics are applied, and the simulator mints a fresh
        execution id per event, so it cannot redeliver.

        **What it cost is booked whatever the cash** (v4.4, V44-F59). A venue fills at
        its price and charges its commission, and an order sent for all the cash can
        come to more than it. The trade happened, so the difference is a debit, which
        lending or a deposit makes good and which leaves nothing to buy with until then.
        Until v4.4 it raised ``InsufficientFundsError``: the book could not record a
        trade its own venue had done, and a session delivered the fill went no further.
        A fill the run's own model makes is still paid from cash the account holds, and
        stops the run when it cannot be.

        **The strategies that asked for the order are told** at the end of the next step,
        or by :meth:`deliver_order_news` before it (v4.4, ADR-0098): in ``on_fill`` and
        ``on_order``, or in ``on_child_fill`` when ``child_id`` names the child of the
        order that filled.

        Returns:
            The next state and the fills and trades this report produced. A
            report whose ``execution_id`` has already been applied returns the
            state unchanged and no fills or trades.

        Raises:
            RuntimeValidationError: If the report is denominated in a currency
                this pipeline does not settle, or -- since v4.4, in a run that
                settles several -- in another than its registry says the
                instrument trades in (V44-F44).
        """

        if state.config.instruments is not None:
            state = _in_effect(state, report.timestamp)
        if report.execution_id in state.execution.reports:
            return state, (), ()
        _require_traded_currency(state, report)

        applied, fills, trades = _apply_reports(
            _record_venue_execution(state, order, report), order, (report,), rates, reported=True
        )
        applied = _heard(
            applied,
            report.order_id,
            applied.trade_records[-1].contributions,
            execution_id=report.execution_id,
            child_id=child_id,
        )
        if state.config.routing is ExecutionRouting.EXTERNAL:
            # What it is an alternative to is at the venue too: it is asked for that
            # much less of each (ADR-0099).
            applied = _alternatives_asked(applied, order, report.fill_quantity, report.timestamp)
        return evolve(applied, id_position=id_position_after(applied.id_position)), fills, trades

    @staticmethod
    @in_accounting_context
    def apply_terminal_outcome(
        state: ExecutionPipelineState,
        order: OMSOrder,
        outcome: OrderStatus,
        timestamp: float,
        reason: str = "",
    ) -> ExecutionPipelineState:
        """End a working order the venue has reported dead, and free what it held.

        The counterpart to :meth:`apply_execution_report`, for the outcome that
        is not a fill. Under :attr:`ExecutionRouting.EXTERNAL` an accepted order
        is left working for a broker adapter to route, and its reservation and
        contribution stay held -- correctly, because the order is live and that
        capital is committed. Until now nothing could end such an order: a venue
        *fill* had a route home and a venue rejection, cancellation or expiry had
        none, so a working order and both its allocation ledgers were held
        indefinitely. That is the gap this closes.

        The caller supplies the outcome; the pipeline never infers it. Nothing
        here contacts a venue, builds a ``BrokerState``, or consults
        :mod:`alphalab.broker.reconciliation` -- the venue is the authority for
        what happened, and this is only the state transition that follows from
        being told. It is therefore independent of transport, and of routing: it
        works on any working order, and checks no routing mode.

        The transition itself is the existing one.
        :class:`~alphalab.oms.engine.OMSEngine` moves the order and emits its
        lifecycle event, which also moves it between the active and completed
        sets, and :func:`_release_if_terminal` retires the reservation and the
        contribution exactly as it does for every other terminal transition. No
        second terminal state machine is introduced and no new event type is
        added.

        A partial fill already applied is untouched. ``Order.cancel`` preserves
        ``filled_quantity`` and ``average_fill_price``, so cancelling a partially
        filled order closes only the quantity still working. **Cancellation is
        not an implicit fill**: no fill, trade or portfolio effect is produced
        here at all.

        The strategies that asked for the order are told at the end of the next step,
        ``reason`` with it whatever the outcome (v4.4, ADR-0098): until then nobody was,
        and an order a strategy waited on ended in silence.

        ``reason`` is recorded only for ``REJECTED``, because
        :class:`~alphalab.oms.events.OrderRejected` is the only one of the three
        events that carries the field. Giving ``OrderCancelled`` and
        ``OrderExpired`` one would change the OMS event shape, and OMS events are
        part of the snapshot payload whose schema v2.9 has just declared -- so a
        reason that cannot be recorded is dropped rather than the payload
        changed. An empty ``reason`` is passed through as empty: a caller who
        said nothing is recorded as having said nothing, not given an invented
        explanation.

        Args:
            state: The pipeline state holding the working order.
            order: The order the venue reported on.
            outcome: ``CANCELLED``, ``REJECTED`` or ``EXPIRED``.
            timestamp: When the outcome is recorded.
            reason: Why the venue refused it. Recorded for ``REJECTED`` only.

        Returns:
            The state with the order terminal and both allocation ledgers
            retired.

        Raises:
            RuntimeValidationError: If ``outcome`` is not one of the three
                terminal outcomes. A status that is reached by trading is not
                something a caller may assert.
            UnknownOrderError: If the order is not in the book.
            InvalidTransitionError: If the order cannot make the transition --
                it is already terminal, or it is partially filled and the
                outcome is ``REJECTED``, which ``Order.reject`` refuses because
                an order that has already traded cannot be rejected. Both rules
                are the OMS lifecycle's own and are preserved rather than
                relaxed here.
        """

        if outcome not in _TERMINAL_OUTCOMES:
            permitted = ", ".join(status.name for status in _TERMINAL_OUTCOMES)
            raise RuntimeValidationError(
                f"{outcome} is not a terminal outcome a caller may report. "
                f"Permitted outcomes are {permitted}. A status reached by trading "
                "is applied from an execution report, not asserted -- see "
                "ExecutionPipeline.apply_execution_report."
            )

        named = str(order.order_id.value)
        asked = AllocationEngine.contributions_for(state.allocation, named)
        terminated = evolve(
            state, oms=_terminate_order(state.oms, order, outcome, reason, timestamp)
        )
        released = _release_if_terminal(terminated, order.order_id, timestamp)
        released = _heard(released, named, asked, reason=reason)
        return evolve(released, id_position=id_position_after(released.id_position))

    @staticmethod
    @in_accounting_context
    def work_child(
        state: ExecutionPipelineState,
        child: ChildOrder,
        working: Decimal,
        event: MarketEvent,
        policy: FillPolicy,
        rates: FxRates = NO_RATES,
        *,
        arriving: bool,
        late: bool = False,
        opening: bool = False,
        queue_turn: QueueTurn | None = None,
    ) -> ChildTurn:
        """One execution-algorithm child's turn at ``event``, its fill settled on the parent.

        The historical counterpart of routing a child to a venue (v4.1.1, ledger
        FUT-009). The parent is the OMS order the algorithm works under
        :attr:`ExecutionRouting.ALGORITHMIC`; the child is not an order of its
        own. The **fill policy** decides what the child's ``working`` quantity
        gets from the liquidity ``event`` showed -- a liquidity cap is the run's, and
        its children share it (v4.5) -- and the **simulator** prices it by the run's
        cost model.
        The fill is then applied to the parent by the path every simulated and
        venue fill takes: the OMS records a partial fill (or the fill that
        completes the parent), the portfolio books it, the allocation
        reservation is consumed, and the trade record carries the parent's
        contributions, so attribution splits by the strategies that asked.

        The child's terms are the order's: a ``MARKET`` child has one attempt at
        the event's price and what it does not fill is withdrawn (``CANCELLED``);
        a ``LIMIT`` child meets the market as a taker on its first turn
        (``arriving``) when the cost model prices taking it within its limit,
        and otherwise rests, and from its next turn fills at its limit, as a
        maker, when the market trades through it -- the rules :func:`_work_order`
        applies to an order. An arriving child sees only ``event``'s price: a
        bar's open and range were over before it was released (V44-F26). So
        does a resting child at a bar that opened before it was released
        (``late``, v4.4): a coarser bar than the one it was released at, say.
        One held from an earlier event, whose limit the market was within, takes
        at the first price it meets: at ``event``'s own where it is ``arriving``,
        and at the open of a bar it was there for where it is ``opening``, resting
        through the bar when that is past its limit (v4.4, V44-F58).
        Nothing here reads a later event: ``event`` is the one the child is
        worked at, and the caller decides which events a child may see.

        ``queue_turn`` is a queue model's answer for a resting ``LIMIT`` child at
        ``event`` (v4.3, ADR-0061): its resting turn fills nothing until the
        model puts it at the front of its price level, and no more than the
        model says traded beyond the queue ahead of it, the fill policy deciding
        within that -- what a resting limit order's turn is under a queue model
        (FUT-011). A child taking the market on its first turn is not governed.
        One that recorded orders met (:attr:`~alphalab.execution.queue.QueueTurn.reach`,
        v4.4, ADR-0087) fills at its limit, sized by what they met it with, at an
        event that prices nothing too.

        In a run whose fill policy walks the book (v4.4, ADR-0086) a child that
        takes does so at the prices its instrument displays, an execution at
        each, and waits while no displayed book stands (:attr:`ChildTurn.waits`).

        Raises:
            RuntimeValidationError: If the run does not route algorithmically;
                ``event`` is not of the child's asset or carries no price; the
                parent is unknown, finished, or not the child's; or ``working``
                is not positive or exceeds what the parent has left unfilled --
                the over-execution the parent's quantity forbids.
        """

        if state.config.instruments is not None:
            state = _in_effect(state, event.timestamp)
        if state.config.routing not in (ExecutionRouting.ALGORITHMIC, ExecutionRouting.NAMED):
            raise RuntimeValidationError(
                f"Children are worked by the pipeline only under ALGORITHMIC or NAMED routing; "
                f"this run routes {state.config.routing.name}."
            )
        state = _sharing(state, policy)
        met = None if queue_turn is None else queue_turn.reach
        # What recorded orders met it with, where the queue model says they did.
        available = None if queue_turn is None or met is None else queue_turn.eligible
        priced = _market_price(event)
        if priced is None and met is not None and _about(event) == child.asset_id:
            # A book with an empty side: its recorded orders met the child all the same.
            priced = child.asset_id, state.market_prices[child.asset_id]
        if priced is None or priced[0] != child.asset_id:
            raise RuntimeValidationError(
                f"Child {child.child_id} trades {child.asset_id}; the event prices "
                f"{'nothing' if priced is None else priced[0]}."
            )
        parent_id = OrderId(UUID(child.parent_order_id))
        if not state.oms.orders.contains(parent_id):
            raise RuntimeValidationError(f"Child {child.child_id} names an unknown parent.")
        parent = state.oms.orders.find(parent_id)
        if not parent.is_open or parent.asset_id != child.asset_id or parent.side != child.side:
            raise RuntimeValidationError(
                f"Child {child.child_id} cannot work parent {child.parent_order_id}: it is "
                f"{parent.status} on {parent.asset_id} {parent.side}."
            )
        if working <= Decimal("0") or working > parent.remaining_quantity:
            raise RuntimeValidationError(
                f"Child {child.child_id} would work {working} with parent "
                f"{child.parent_order_id} {parent.remaining_quantity} short of filled."
            )

        # The child as the policy and the cost model see it: the parent's
        # identity, side and asset, the child's quantity, order type and limit.
        view = replace(
            parent,
            order_type=child.order_type,
            limit_price=child.limit_price,
            remaining_quantity=working,
            time_in_force=TimeInForce.GTC,
        )
        market = priced[1]
        price: Decimal | None = market
        passive = False
        limited = child.order_type is OrderType.LIMIT
        book: _Book | None = None
        if state.execution.walked is not None:
            policy, book = _book_for(state, event, child.asset_id, policy)
            if book is not None and (arriving or not limited) and not book.stands:
                waits = not limited or _takes(state, view, book)
                return ChildTurn(state, (), (), (), Decimal("0"), None, waits)
        if (
            limited
            and (arriving or opening)
            and _venue_blocks(state, child.asset_id, event.timestamp, market)
        ):
            # Halted or outside the band: it takes or rests, where trading resumes, as
            # this market leaves it (V44-F58).
            waits = _child_to_take(state, child, event)
            return ChildTurn(state, (), (), (), Decimal("0"), None, waits)
        opened = event.bar.open if opening and isinstance(event, BarClosed) else None
        taking = not limited or arriving
        if (
            limited
            and opened is not None
            and _within_limit(view, _taker_price(state, view, event, opened))
        ):
            price, taking = opened, True
        elif limited:
            if arriving:
                if book is None and not _within_limit(
                    view, _taker_price(state, view, event, market)
                ):
                    # It rests from here: what this event showed besides its
                    # price happened before the child was there (V44-F26).
                    price = None
            else:
                passive = True
                if queue_turn is not None and not queue_turn.may_fill:
                    # Not yet at the front of its level: it rests on (ADR-0061).
                    price = None
                elif met is not None:
                    price = child.limit_price
                else:
                    price = _resting_fill_price(view, event, late=late)
        if price is None:
            return ChildTurn(state, (), (), (), Decimal("0"), None)

        if taking and _short_waits(state, parent, event.timestamp):
            # A short sale its venue lets take nothing now (ADR-0105): a market child is
            # withdrawn as one that finds nobody is, and a limit child is still to take, or
            # rests, as this market leaves it.
            if not limited:
                return ChildTurn(state, (), (), (), Decimal("0"), OrderStatus.CANCELLED)
            waits = _child_to_take(state, child, event)
            return ChildTurn(state, (), (), (), Decimal("0"), None, waits)
        there = None if arriving or late else event
        displayed = book is not None and (taking or book.now)
        if _venue_blocks(state, parent.asset_id, event.timestamp, price) or (
            not displayed
            and queue_turn is None
            and _locked(state, parent.asset_id, parent.side, event.timestamp, price, there)
        ):
            # Halted, outside the band (FUT-020) or at a limit nobody trades at with its
            # side: the child does not trade here, and is withdrawn as an unfilled market
            # child is, its limit child resting on; the parent's schedule continues.
            unworked = OrderStatus.CANCELLED if child.order_type is OrderType.MARKET else None
            return ChildTurn(state, (), (), (), Decimal("0"), unworked)
        taken: _Taken = ()
        if book is not None and not passive:
            decision, taken = _offered(state, view, event.timestamp, policy, book)
        else:
            if book is not None and book.now and met is not QueueReach.TRADED:
                policy, taken = _shown_to(state, view, event.timestamp, policy, book, price)
            already = (
                _taken_already(state, child.asset_id, view.side, event)
                if available is None
                else Decimal("0")
            )
            decision = _decide_fill(
                policy, view, event, price, _whole_units(state), available, already
            )
        if passive and queue_turn is not None and queue_turn.eligible is not None:
            decision = _within_queue(decision, view, queue_turn.eligible, _whole_units(state))
        if decision.status is FillStatus.REJECTED:
            return ChildTurn(state, (), (), (), Decimal("0"), OrderStatus.REJECTED)
        if decision.status is FillStatus.EXPIRED:
            return ChildTurn(state, (), (), (), Decimal("0"), OrderStatus.EXPIRED)
        unfilled = OrderStatus.CANCELLED if child.order_type is OrderType.MARKET else None
        if decision.status is FillStatus.NO_FILL:
            return ChildTurn(state, (), (), (), Decimal("0"), unfilled)

        quantity = working if decision.quantity is None else min(decision.quantity, working)
        # Status against the parent, as a venue fill's is: a fill completes the
        # parent only when it leaves nothing of the parent unfilled.
        status = (
            FillStatus.FULL_FILL
            if quantity >= parent.remaining_quantity
            else FillStatus.PARTIAL_FILL
        )
        try:
            if book is not None and not passive:
                current, reports, fills, trades = _fill_taken(
                    state, parent, event.timestamp, book, taken, rates
                )
            else:
                current, reports = _execute_order(
                    state,
                    parent,
                    FillDecision(status, quantity),
                    event,
                    price=price,
                    passive=passive,
                    available=available,
                )
                current = _taken_off(current, parent.asset_id, parent.side, _first(taken, quantity))
                current, fills, trades = _apply_reports(current, parent, reports, rates)
        except InsufficientFundsError:
            # The account cannot pay for this child: it did not trade, and is withdrawn as one
            # that found nobody is. Its parent's schedule goes on (ADR-0118). The identifiers
            # its fill had drawn are spent all the same, here as in a run restored after it.
            spent = evolve(state, id_position=id_position_after(state.id_position))
            return ChildTurn(spent, (), (), (), Decimal("0"), OrderStatus.CANCELLED)
        outcome = OrderStatus.FILLED if quantity == working else unfilled
        if current.oms.orders.find(parent_id).is_closed:
            # The parent is done, and its strategies are told so with its last fill (ADR-0098).
            asked = AllocationEngine.contributions_for(state.allocation, child.parent_order_id)
            current = _heard(current, child.parent_order_id, asked)
        return ChildTurn(
            evolve(current, id_position=id_position_after(current.id_position)),
            reports,
            fills,
            trades,
            quantity,
            outcome,
        )

    @staticmethod
    @in_accounting_context
    def deliver_child_fills(
        state: ExecutionPipelineState,
        event: MarketEvent,
        fills: Sequence[tuple[str, ExecutionReport]],
        context_factory: ContextFactory,
        fill_policy: FillPolicy,
        rates: FxRates = NO_RATES,
    ) -> tuple[ExecutionPipelineState, tuple[Intent, ...]]:
        """Tell each strategy what its parents' children filled at ``event``, and route its answer.

        The strategy feedback of execution-algorithm children (v4.3, ADR-0061).
        ``fills`` are the children's fills at ``event``, in the order they
        happened, each as its child's id and the execution report it settled
        through on its parent (:meth:`work_child`). Each strategy that
        contributed to the parent, is running, is subscribed to ``child_fills``
        and defines ``on_child_fill`` receives a
        :class:`~alphalab.strategy.events.ChildFillReceived` with its share,
        divided as a fill's is. It sees the book as the children leave it, and
        what it asks for goes through allocation, risk and the OMS like any
        intent, resting until its asset's next event, as what a strategy asks
        for from a fill does; its exercise instructions and elections take
        effect at ``event``'s instant. A run none of whose strategies would
        receive one builds nothing, dispatches nothing, and is the run it was.

        A parent that ended at the event -- filled by its last child, or cancelled,
        expired or refused by its plan -- is told after its fills, in ``on_order``
        (v4.4, ADR-0098): until then a strategy whose orders a plan worked heard that
        each was accepted and never that it was over (V44-F60).
        """

        if state.config.instruments is not None:
            state = _in_effect(state, event.timestamp)
        untold = state.execution.untold
        if not (fills or untold) or not _hears(state.strategy):
            return state, ()
        instant = event.timestamp
        deliveries: list[tuple[str, StrategyInboundEvent]] = []
        if fills and _wants_child_fills(state.strategy):
            # Each fill's contributions as its trade record holds them -- the
            # parent's own leave the ledger once it is filled -- read from the
            # records the children's fills just appended.
            records = state.trade_records[max(0, len(state.trade_records) - len(fills)) :]
            recorded = {record.trade_id: record.contributions for record in records}
            for child_id, report in fills:
                contributions = recorded.get(
                    report.execution_id
                ) or state.allocation.contributions.get(report.order_id, ())
                parent = state.oms.orders.find(OrderId(UUID(report.order_id)))
                deliveries.extend(_child_fill_told(parent, child_id, report, contributions))
        if untold:
            deliveries.extend(_news_events(state, untold, instant))
            state = _with_untold(state, ())
        if not deliveries:
            return state, ()

        populated = _populate_context(context_factory, state, rates, instant)
        strategy, intents = StrategyEngine.deliver(state.strategy, deliveries, populated, instant)
        current, ordered, amended = _instructions_requested(
            evolve(state, strategy=strategy),
            intents,
            instant,
            event=event,
            policy=fill_policy,
            rates=rates,
            rest=True,
        )
        if ordered:
            current, _, _ = _answered(
                current, event, ordered, amended, current.market_prices, rates, fill_policy, instant
            )
        else:
            current = _answers_heard(current, amended, ())
        current = _instructed_at_the_end(current, intents, instant, rates)
        current, answers, _ = _published(current, intents, event, context_factory, rates, instant)
        return (
            evolve(current, id_position=id_position_after(current.id_position)),
            (*intents, *answers),
        )

    @staticmethod
    @in_accounting_context
    def deliver_order_news(
        state: ExecutionPipelineState,
        context_factory: ContextFactory,
        timestamp: float,
        rates: FxRates = NO_RATES,
    ) -> tuple[ExecutionPipelineState, tuple[Intent, ...], tuple[OMSOrder, ...]]:
        """Tell the strategies now what has become of their orders, and place what they answer.

        What a venue filled or ended since the last step, and what a split or a
        settlement ended (:attr:`~alphalab.execution.state.ExecutionState.untold`,
        v4.4, ADR-0098). The next step would tell it at its end, as a backtest's does.
        This is for a market that is quiet: a fill is acted on when it arrives, not when
        a price next
        changes. The strategies see the book at ``timestamp``, and what they ask for is
        placed as from any feedback, resting until its asset's next event where the
        run simulates its orders. Nothing happens when there is nothing to tell.

        Raises:
            RuntimeValidationError: If ``timestamp`` is before the last event the
                pipeline processed.
        """

        if state.config.instruments is not None:
            state = _in_effect(state, timestamp)
        last = state.market.events[-1] if len(state.market.events) else None
        if not state.execution.untold or last is None:
            return state, (), ()
        _require_not_before_last_event(state, timestamp, "News of an order")
        answered = _told(state, last, context_factory, rates, timestamp)
        return _with_what_is_published(answered, last, context_factory, rates, timestamp)

    @staticmethod
    @in_accounting_context
    def note_order(
        state: ExecutionPipelineState, order: OMSOrder, said: str
    ) -> ExecutionPipelineState:
        """Have the strategies that asked for ``order`` told ``said`` of it (v4.4, ADR-0098).

        For what a venue says of an order that goes on working, a cancel it would not
        make, say. Nothing about the order changes; they hear where it stands, and this,
        in ``on_order`` at the end of the next step.
        """

        named = str(order.order_id.value)
        asked = AllocationEngine.contributions_for(state.allocation, named)
        noted = _heard(state, named, asked, reason=said)
        return evolve(noted, id_position=id_position_after(noted.id_position))

    @staticmethod
    @in_accounting_context
    def refuse_ask(
        state: ExecutionPipelineState, ask: VenueAsk, reason: str, timestamp: float
    ) -> ExecutionPipelineState:
        """Record that what a strategy asked of an order could not be asked of its venue.

        As a cancel or an amendment a simulated run refuses is recorded, in the strategy
        runtime's log, and told to the strategy at the end of the next step (v4.4,
        ADR-0098): the order works on as it was.
        """

        refused, said = _ask_refused(state, ask, reason, timestamp)
        refused = _answers_heard(refused, _Routed(refused=said), ())
        return evolve(refused, id_position=id_position_after(refused.id_position))

    @staticmethod
    @in_accounting_context
    def apply_amendment(
        state: ExecutionPipelineState,
        order: OMSOrder,
        quantity: Decimal,
        limit_price: Decimal | None,
        timestamp: float,
        rates: FxRates = NO_RATES,
        *,
        reason: str = "",
    ) -> ExecutionPipelineState:
        """Take in a working order's amendment at its venue: the book follows it (v4.4, ADR-0098).

        ``quantity`` is the order's whole quantity now, what has filled included, and
        ``limit_price`` its limit, ``None`` where it did not move. The order keeps its
        identifier; what each strategy asked of it, and the capital it holds, move with
        it. It is judged by nothing: the venue has done it. The strategies that asked
        for it are told where it stands at the end of the next step.

        Until v4.4 the book kept the order as it was sent, and the first fill past the
        old quantity stopped the session (V44-F60).

        Raises:
            InvalidTransitionError: If the order is not working, or ``quantity`` leaves
                nothing of it to work.
            MissingRateError: If the order now commits capital it did not, in a currency
                ``rates`` cannot express in the budget's.
        """

        if state.config.instruments is not None:
            state = _in_effect(state, timestamp)
        named = str(order.order_id.value)
        asked = AllocationEngine.contributions_for(state.allocation, named)
        moved = None if limit_price == order.limit_price else limit_price
        unit = None
        if quantity > order.quantity:
            mark = state.market_prices[order.asset_id]
            unit = _in_budget_currency(
                state,
                _unit_value(state, order.asset_id, mark).copy_abs(),
                _settlement_currency_for(state, order.asset_id),
                rates,
                timestamp,
            )
        amended = _resized(
            _made_there(state, order, quantity), order, quantity, timestamp, moved, unit
        )
        amended = _heard(amended, named, asked, reason=reason)
        return evolve(amended, id_position=id_position_after(amended.id_position))

    @staticmethod
    @in_accounting_context
    def process_timer(
        state: ExecutionPipelineState,
        timer: TimerEvent,
        context_factory: ContextFactory,
        rates: FxRates = NO_RATES,
    ) -> tuple[ExecutionPipelineState, tuple[Intent, ...], tuple[OMSOrder, ...]]:
        """Deliver a timer to the strategies subscribed to ``timers``, and place what they ask for.

        Until v3.11 the dispatcher routed :class:`~alphalab.strategy.events.TimerEvent`
        to ``on_timer`` and nothing on the execution path delivered one (ledger
        EXE-005). Who decides *when* a timer fires is the driver's business --
        :meth:`~alphalab.runtime.run.RunEngine.fire_timer` -- as it is for a
        record. A timer is an instant, not a market observation: the strategies
        see the book as it stands, and their orders **rest** until each asset's
        next event, exactly as a strategy stopped between events has its
        shutdown orders rest. What becomes of those orders is fed back to
        subscribers as for any step.

        Returns:
            The state, the intents the timer produced, and the orders placed.

        Raises:
            RuntimeValidationError: If the timer is before the last event the
                pipeline processed.
        """

        if state.config.instruments is not None:
            state = _in_effect(state, timer.timestamp)
        last = state.market.events[-1] if len(state.market.events) else None
        if last is not None and timer.timestamp < last.timestamp:
            raise RuntimeValidationError(
                f"A timer at {timer.timestamp!r} fires before the last event this pipeline "
                f"processed, at {last.timestamp!r}."
            )
        answered = _deliver_instant(state, timer, last, context_factory, rates)
        return _with_what_is_published(answered, last, context_factory, rates, timer.timestamp)

    @staticmethod
    @in_accounting_context
    def process_wake(
        state: ExecutionPipelineState, context_factory: ContextFactory, rates: FxRates = NO_RATES
    ) -> tuple[ExecutionPipelineState, tuple[Intent, ...], tuple[OMSOrder, ...]]:
        """Give the first timer a strategy asked for to it, and place what it asks (v4.5, ADR-0109).

        What :attr:`~alphalab.execution.state.ExecutionState.wakes` holds first, at the instant
        it was asked for: ``on_timer`` of the strategy that asked, and of no other, whatever it
        subscribes to. Its orders rest until each asset's next event, as a timer's do. When it
        is due is the driver's to say (:meth:`~alphalab.runtime.run.RunEngine.wake_due`). A
        strategy that has stopped since is not woken, and the timer is gone.

        Raises:
            RuntimeValidationError: If no timer is waiting, or the first is before the last
                event the pipeline processed.
        """

        if not state.execution.wakes:
            raise RuntimeValidationError("No strategy of this run waits to be woken.")
        due = state.execution.wakes[0]
        if state.config.instruments is not None:
            state = _in_effect(state, due.at)
        last = state.market.events[-1] if len(state.market.events) else None
        _require_not_before_last_event(state, due.at, f"{due.strategy_id}'s timer {due.name!r}")
        answered = _woken(state, context_factory, rates)
        return _with_what_is_published(answered, last, context_factory, rates, due.at)

    @staticmethod
    @in_accounting_context
    def process_observation(
        state: ExecutionPipelineState,
        event: ObservationReceived,
        context_factory: ContextFactory,
        rates: FxRates = NO_RATES,
    ) -> tuple[ExecutionPipelineState, tuple[Intent, ...], tuple[OMSOrder, ...]]:
        """Deliver a record that has become knowable, and place what it asks for (OFE-009).

        Strategies subscribed to ``observations`` -- or to the record's subject
        -- that define ``on_observation`` receive it, seeing the book as it
        stands at ``event.timestamp``. Like a timer it is an instant, not a
        price: what they ask for **rests** until each asset's next event, so an
        order decided on information known at ``t`` never fills at a price
        printed before ``t``. Which records are due, and in what order, is the
        driver's business (:meth:`~alphalab.runtime.run.RunEngine.deliver_observation`).

        Nothing happens -- the same state is returned -- when no running
        strategy both accepts the observation and defines the hook
        (:func:`wants_observation`).

        Returns:
            The state, the intents the observation produced, and the orders
            placed.

        Raises:
            RuntimeValidationError: If the observation is delivered before the
                last event the pipeline processed.
        """

        if state.config.instruments is not None:
            state = _in_effect(state, event.timestamp)
        last = state.market.events[-1] if len(state.market.events) else None
        if last is not None and event.timestamp < last.timestamp:
            raise RuntimeValidationError(
                f"An observation known at {event.timestamp!r} is delivered after the last event "
                f"this pipeline processed, at {last.timestamp!r}: acting on it now would act on "
                "information as of an instant the market has already moved past."
            )
        if not wants_observation(state.strategy, event.subject):
            return state, (), ()
        answered = _deliver_instant(state, event, last, context_factory, rates)
        return _with_what_is_published(answered, last, context_factory, rates, event.timestamp)

    @staticmethod
    @in_accounting_context
    def close_slice(
        state: ExecutionPipelineState,
        context_factory: ContextFactory,
        rates: FxRates = NO_RATES,
        *,
        fill_policy: FillPolicy | None = None,
    ) -> tuple[ExecutionPipelineState, tuple[Intent, ...], tuple[OMSOrder, ...]]:
        """Deliver the instant of the last event, complete, to ``slices`` subscribers.

        A strategy trading across instruments is dispatched once per record, so
        at any one record it sees an instant part-way through. The driver calls
        this once every record of an instant has been published -- a backtest
        when the next instant's first record arrives and when its data ends,
        :meth:`~alphalab.runtime.run.RunEngine.close_slice` for the rule -- and
        each running strategy subscribed to ``slices`` that defines ``on_slice``
        receives a :class:`~alphalab.strategy.events.SliceClosed` naming every
        asset the instant was about, with the book and every price as they stand
        (ledger EXE-004).

        What the strategies ask for **rests** until each asset's next event, as
        a timer's orders do: the instant's own events have been worked, and an
        order placed after them cannot have traded on them. A market order fills
        at its asset's next event's price; ``OrderTerms.at_open()`` takes the next
        daily bar's open instead.

        Packages (v4.3, ADR-0062) with a leg in the instant's assets have their
        turn first, by ``fill_policy`` -- the run's, which
        :meth:`~alphalab.runtime.run.RunEngine.close_slice` gives; an immediate
        fill when none is. A package fills only when every leg was priced at
        the instant and would fill in full, each at its own price there, and its
        fills' feedback is delivered as a step's is; otherwise no leg fills.

        In a run that judges its account once an instant is whole (v4.5, ADR-0127) that is
        first: what it is worth now, its highest value and its day's loss, and whatever its
        margin and its dealers call for.

        Nothing happens -- the same state is returned -- when no event has been
        published, or when there is nothing to judge, no package is working in the instant and
        no running strategy both subscribes to slices and defines ``on_slice``
        (:func:`wants_slices`). Which instants have been closed is the run's to
        remember, as its record cursor is:
        :meth:`~alphalab.runtime.run.RunEngine.close_slice` closes each once.

        Returns:
            The state, the intents the slice produced (feedback included), and
            the orders placed.
        """

        events = state.market.events
        if not len(events):
            return state, (), ()
        last = events[-1]
        at = last.timestamp
        assets = _instant_assets(events, at)
        current = state
        intents: tuple[Intent, ...] = ()
        orders: tuple[OMSOrder, ...] = ()
        policy: FillPolicy = ImmediateFill() if fill_policy is None else fill_policy
        if current.risk.instant_open:
            current, intents, orders = _judged(current, last, context_factory, rates, policy)
        if _packages_working(current, assets):
            contributions_before = current.allocation.contributions
            records_before = len(current.trade_records)
            current, worked = _work_packages(_sharing(current, policy), at, assets, policy, rates)
            current, said, _, answered = _deliver_feedback(
                current,
                last,
                context_factory,
                current.market_prices,
                rates,
                policy,
                routed=worked,
                requests=(),
                contributions_before=contributions_before,
                records_before=records_before,
                at=at,
            )
            current = _instructed_at_the_end(current, said, at, rates)
            intents = (*intents, *said)
            orders = (*orders, *worked.orders, *answered.orders)
        if not wants_slices(current.strategy):
            answered_all = (current, intents, orders)
            return _with_what_is_published(answered_all, last, context_factory, rates, at)
        # Derived, not drawn from the run's identifier stream: closing a slice
        # must not move every identifier minted after it.
        event = SliceClosed(f"SLICE-{instant_key(at)}", at, assets)
        current, sliced, placed = _deliver_instant(current, event, last, context_factory, rates)
        answered_all = (current, (*intents, *sliced), (*orders, *placed))
        return _with_what_is_published(answered_all, last, context_factory, rates, at)

    @staticmethod
    @in_accounting_context
    def stop_strategies(
        state: ExecutionPipelineState,
        context_factory: ContextFactory,
        timestamp: float,
        rates: FxRates = NO_RATES,
        strategy_ids: Iterable[str] | None = None,
    ) -> tuple[ExecutionPipelineState, tuple[Intent, ...], tuple[OMSOrder, ...]]:
        """Stop strategies: ``on_shutdown``, then ``on_stop``, then ``STOPPED`` (ledger EXE-005).

        ``strategy_ids`` names which; ``None`` stops every running or paused
        strategy. Each sees the book as it stands, as of ``timestamp`` -- the
        instant it is stopped, which is not before the last event -- and what
        its ``on_shutdown`` asks for goes through allocation, risk and the OMS
        like any intent. The orders **rest**: a simulated one fills at its
        asset's next event, and a live run routes it
        (:meth:`~alphalab.runtime.live.LiveSession.stop`). A backtest whose data
        has ended has no next event, so its shutdown orders are left working,
        and :attr:`~alphalab.runtime.run.RunState.working_orders` says so: a
        position is flattened at a price the run observes, never at one it
        invents.

        Returns:
            The state, the shutdown intents and the orders they placed.

        Raises:
            RuntimeValidationError: If ``timestamp`` is before the last event
                the pipeline processed: a strategy cannot be stopped in the past.
        """

        if state.config.instruments is not None:
            state = _in_effect(state, timestamp)
        last = state.market.events[-1] if len(state.market.events) else None
        if last is not None and timestamp < last.timestamp:
            raise RuntimeValidationError(
                f"Strategies stopped at {timestamp!r} would be stopped before the last event "
                f"this pipeline processed, at {last.timestamp!r}."
            )
        populated = _populate_context(context_factory, state, rates, timestamp)
        strategy, intents = StrategyEngine.stop(state.strategy, populated, timestamp, strategy_ids)
        current = _instructed_at_the_end(
            evolve(state, strategy=strategy), intents, timestamp, rates
        )
        current, ordered, amended = _instructions_requested(
            current,
            intents,
            timestamp,
            event=last,
            policy=StaticFill(FillStatus.FULL_FILL, None),
            rates=rates,
            rest=True,
        )
        if not ordered or last is None:
            # With no event processed there is no price to size or judge an
            # order by; the intents are reported and nothing is placed.
            return _with_what_is_published(
                (
                    evolve(current, id_position=id_position_after(current.id_position)),
                    intents,
                    amended.orders,
                ),
                last,
                context_factory,
                rates,
                timestamp,
            )

        allocation, requests, _ = _allocate(
            current, ordered, current.market_prices, rates, timestamp
        )
        current = evolve(current, allocation=allocation)
        current, routed = _route_requests(
            current,
            last,
            ordered,
            requests,
            StaticFill(FillStatus.FULL_FILL, None),
            rates,
            rest=True,
            at=timestamp,
        )
        return _with_what_is_published(
            (
                evolve(current, id_position=id_position_after(current.id_position)),
                intents,
                (*amended.orders, *routed.orders),
            ),
            last,
            context_factory,
            rates,
            timestamp,
        )

    @staticmethod
    @in_accounting_context
    def apply_cash_flow(
        state: ExecutionPipelineState,
        flow: CashFlow,
        timestamp: float,
        rates: FxRates = NO_RATES,
        *,
        pays_at: float | None = None,
        withheld: Decimal = Decimal("0"),
    ) -> ExecutionPipelineState:
        """Book a dividend, interest, a fee or a funding payment (ledger ACC-006).

        The portfolio books it --
        :meth:`~alphalab.portfolio.engine.PortfolioEngine.apply_cash_flow`: cash
        and realized P&L move by the signed amount -- the risk state is resynced
        from the book, and an equity point is recorded, so the equity curve
        shows the payment at the instant it was made. Which cash flows a run
        receives, and when, is the driver's to say: they are reference data, not
        market data. One earned now and paid later says when it is paid, by ``pays_at``,
        and what is kept from it as tax, by ``withheld`` (v4.5, ADR-0108).

        Raises:
            RuntimeValidationError: If ``timestamp`` is before the last event
                the pipeline processed, or the flow is in a currency this
                pipeline does not settle -- booking it would make the book one
                no valuation of it can express (ADR-0028).
        """

        if state.config.instruments is not None:
            state = _in_effect(state, timestamp)
        _require_not_before_last_event(state, timestamp, "A cash flow")
        if flow.currency not in state.config.settlement_currencies:
            raise RuntimeValidationError(
                f"A {flow.kind.value} in {flow.currency!r} cannot be booked by a pipeline that "
                f"settles in {sorted(state.config.settlement_currencies)}; add it to "
                "ExecutionPipelineConfig.also_settles to hold it."
            )
        portfolio = PortfolioEngine.apply_cash_flow(
            state.portfolio, flow, timestamp, pays_at=pays_at, withheld=withheld
        )
        if flow.kind is not CashFlowKind.PRINCIPAL:  # a notional is lent, and made nobody anything
            earned = ACCOUNTING_CONTEXT.subtract(flow.amount, withheld)
            state = evolve(
                state,
                allocation=_with_what_it_earned(state, flow.asset_id, flow.currency, earned),
            )
        return _after_book_change(state, portfolio, timestamp, rates)

    @staticmethod
    @in_accounting_context
    def deliver_surface(
        state: ExecutionPipelineState, observed: ObservedSurface
    ) -> ExecutionPipelineState:
        """Receive a volatility surface as data, at its knowledge instant (FUT-039, phase 5).

        Kept on the risk state as it arrived -- its surface, instant, source
        and version -- beside every one before; which one a margin check reads
        is :func:`~alphalab.risk.surfaces.select`'s rule, never one not yet
        known. A risk view shows a strategy the latest known.

        Raises:
            RuntimeValidationError: If its knowledge instant is before the last
                event, or the same source's same version was delivered already.
        """

        _require_not_before_last_event(state, observed.known_at, "A surface delivery")
        underlying = observed.surface.underlying_asset_id
        earlier = state.risk.surfaces.get(underlying, ())
        if any((o.source, o.version) == (observed.source, observed.version) for o in earlier):
            raise RuntimeValidationError(
                f"{observed.source}'s surface version {observed.version!r} for {underlying} "
                "was delivered already; a revision is published as a version of its own."
            )
        risk = evolve(
            state.risk, surfaces=state.risk.surfaces.set(underlying, (*earlier, observed))
        )
        return evolve(state, risk=risk, id_position=id_position_after(state.id_position))

    @staticmethod
    @in_accounting_context
    def deliver_auction(
        state: ExecutionPipelineState, delivered: DeliveredAuction
    ) -> ExecutionPipelineState:
        """Receive a venue's auction book or indication as data, at its knowledge instant (FUT-043).

        Kept on the market state as it arrived -- the publication, its
        instant, source and version -- beside every one before. The uncross
        reads the book, and a strategy's ``context.universe.auction`` the book
        and the indication, by one rule with what was declared (the instrument
        package's ``published``); never one not yet known.

        Raises:
            RuntimeValidationError: If its knowledge instant is before the last
                event, or the same source's same version was delivered already.
        """

        _require_not_before_last_event(state, delivered.known_at, "An auction delivery")
        asset = delivered.asset_id
        earlier = state.market.auctions.get(asset, ())
        if any((d.source, d.version) == (delivered.source, delivered.version) for d in earlier):
            raise RuntimeValidationError(
                f"{delivered.source}'s auction publication {delivered.version!r} for {asset} "
                "was delivered already; a correction is published as a version of its own."
            )
        market = evolve(
            state.market, auctions=state.market.auctions.set(asset, (*earlier, delivered))
        )
        return evolve(state, market=market, id_position=id_position_after(state.id_position))

    @staticmethod
    @in_accounting_context
    def deliver_control(
        state: ExecutionPipelineState, delivered: DeliveredControl
    ) -> ExecutionPipelineState:
        """Receive a venue's halt, band or reference as data, at its knowledge instant (FUT-044).

        Kept on the market state as it arrived -- the control, its instant,
        source, notice and version -- beside every one before. From
        :meth:`~alphalab.instrument.controls.DeliveredControl.applies_from` on,
        the order gate applies its notice's latest version known, and a
        strategy's ``context.universe`` shows it; never before.

        Raises:
            RuntimeValidationError: If its knowledge instant is before the last
                event, or the same delivery was received already.
        """

        _require_not_before_last_event(state, delivered.known_at, "A control's delivery")
        earlier = state.market.controls
        if any(item.key == delivered.key for item in earlier):
            raise RuntimeValidationError(
                f"{delivered.source}'s notice {delivered.notice!r} version {delivered.version!r} "
                "was delivered already; a correction is a version of its own."
            )
        market = evolve(state.market, controls=(*earlier, delivered))
        return evolve(state, market=market, id_position=id_position_after(state.id_position))

    @staticmethod
    @in_accounting_context
    def record_terms(
        state: ExecutionPipelineState, asset_id: str, action: str, version: int, timestamp: float
    ) -> ExecutionPipelineState:
        """Record that a corrected version of an action's terms is announced (FUT-038, phase 5).

        A :class:`~alphalab.strategy.events.TermsAnnounced` in the strategy
        runtime's log, at the instant the correction became known.

        Raises:
            RuntimeValidationError: If ``timestamp`` is before the last event.
        """

        _require_not_before_last_event(state, timestamp, "A correction's announcement")
        announced = TermsAnnounced(str(new_id()), timestamp, asset_id, action, version)
        strategy = state.strategy
        return evolve(
            state,
            strategy=strategy.evolved(strategy.strategies, (*strategy.events, announced), ()),
            id_position=id_position_after(state.id_position),
        )

    @staticmethod
    @in_accounting_context
    def record_holders(
        state: ExecutionPipelineState, asset_id: str, action: str, timestamp: float
    ) -> ExecutionPipelineState:
        """Record who holds ``asset_id`` at an elective action's record instant (FUT-030, phase 4).

        Each strategy's signed share as it stands, as a
        :class:`~alphalab.strategy.events.HoldersRecorded` in the strategy
        runtime's log: what each may elect for when the action takes effect.

        Raises:
            RuntimeValidationError: If ``timestamp`` is before the last event.
        """

        _require_not_before_last_event(state, timestamp, "A record instant")
        holders = {
            sid: share
            for sid, share in AllocationEngine.shares_of(state.allocation, asset_id)
            if share
        }
        recorded = HoldersRecorded(str(new_id()), timestamp, asset_id, action, holders)
        strategy = state.strategy
        return evolve(
            state,
            strategy=strategy.evolved(strategy.strategies, (*strategy.events, recorded), ()),
            id_position=id_position_after(state.id_position),
        )

    @staticmethod
    @in_accounting_context
    def amend_delivery(
        state: ExecutionPipelineState,
        holding: str,
        effective_at: float,
        asset_id: str,
        change: PaymentChange,
        timestamp: float,
        rates: FxRates = NO_RATES,
        *,
        delivers_at: float | None = None,
        units: Decimal | None = None,
        reference: str = "",
    ) -> ExecutionPipelineState:
        """Book a later word on units an exchange delivers after its instant (FUT-037, phase 5).

        See :meth:`~alphalab.portfolio.engine.PortfolioEngine.amend_delivery`;
        units written off are taken from each strategy by its part of the
        delivery, and the risk state is resynced as for any change to the book.

        Raises:
            RuntimeValidationError: If ``timestamp`` is before the last event, or
                the amendment does not hold against the book.
        """

        _require_not_before_last_event(state, timestamp, "A delivery amendment")
        try:
            portfolio, lost = PortfolioEngine.amend_delivery(
                state.portfolio, holding, effective_at, asset_id, change, timestamp,
                delivers_at=delivers_at, units=units, reference=reference,
            )  # fmt: skip
        except InvalidTransactionError as exc:
            raise RuntimeValidationError(str(exc)) from exc
        if portfolio is state.portfolio:
            return state  # the run was owed none of it
        allocation = state.allocation
        if lost:
            allocation = AllocationEngine.apply_lifecycle(allocation, asset_id, lost)
        return _after_book_change(evolve(state, allocation=allocation), portfolio, timestamp, rates)

    @staticmethod
    @in_accounting_context
    def amend_payment(
        state: ExecutionPipelineState,
        holding: str,
        effective_at: float,
        currency: str,
        change: PaymentChange,
        timestamp: float,
        rates: FxRates = NO_RATES,
        *,
        per_unit: Decimal | None = None,
        replacement_currency: str | None = None,
        payment_at: float | None = None,
        reference: str = "",
    ) -> ExecutionPipelineState:
        """Book an issuer's later word on a corporate action's payment (FUT-034, phase 4).

        The payment is ``currency``'s consideration of the exchange of
        ``holding`` effective at ``effective_at``; see
        :meth:`~alphalab.portfolio.engine.PortfolioEngine.amend_payment` for
        each :class:`~alphalab.portfolio.settlement.PaymentChange`. A correction
        or a replacement is ``per_unit`` for each unit the holding was when it
        was exchanged, as the exchange recorded it. The risk state is resynced
        and an equity point recorded, as for any cash the book moves: a payment
        that fails leaves buying power, settled cash and collateral as if it had
        never been owed, and a delayed one keeps it out of them until paid.

        Raises:
            RuntimeValidationError: If ``timestamp`` is before the last event, a
                currency is one this pipeline does not settle, or the amendment
                does not hold against the book.
        """

        _require_not_before_last_event(state, timestamp, "A payment amendment")
        for named in (currency, replacement_currency):
            if named is not None and named not in state.config.settlement_currencies:
                raise RuntimeValidationError(
                    f"A payment in {named!r} cannot be booked by a pipeline that settles in "
                    f"{sorted(state.config.settlement_currencies)}."
                )
        units = None
        if change in (PaymentChange.CORRECTED, PaymentChange.REPLACED):
            units = _units_exchanged(state.portfolio, holding, effective_at)
            ledger = state.portfolio.ledger.transactions
            if units is None and payment_chain(ledger, holding, effective_at, currency):
                raise RuntimeValidationError(
                    f"The run's events no longer record how many units of {holding} its "
                    f"exchange at {effective_at!r} exchanged -- a results bound trimmed them -- "
                    "so a payment per unit cannot be booked; keep the portfolio's events."
                )
        try:
            portfolio = PortfolioEngine.amend_payment(
                state.portfolio, holding, effective_at, currency, change, timestamp,
                units=units, per_unit=per_unit, replacement_currency=replacement_currency,
                pays_at=payment_at, reference=reference,
            )  # fmt: skip
        except InvalidTransactionError as exc:
            raise RuntimeValidationError(str(exc)) from exc
        if portfolio is state.portfolio:
            return state  # the run held none of it
        return _after_book_change(state, portfolio, timestamp, rates)

    @staticmethod
    @in_accounting_context
    def record_accrual(
        state: ExecutionPipelineState, key: str, amount: Decimal, currency: str, timestamp: float
    ) -> ExecutionPipelineState:
        """Record one day's accrued interest or fee under ``key``, moving no cash (FUT-023).

        See :meth:`~alphalab.portfolio.engine.PortfolioEngine.record_accrual`.

        Raises:
            RuntimeValidationError: If ``timestamp`` is before the last event, or
                ``currency`` is one this pipeline does not settle.
        """

        _require_not_before_last_event(state, timestamp, "An accrual")
        if currency not in state.config.settlement_currencies:
            raise RuntimeValidationError(
                f"An accrual in {currency!r} cannot be recorded by a pipeline that settles in "
                f"{sorted(state.config.settlement_currencies)}."
            )
        portfolio = PortfolioEngine.record_accrual(
            state.portfolio, key, amount, currency, timestamp
        )
        return evolve(state, portfolio=portfolio, id_position=id_position_after(state.id_position))

    @staticmethod
    @in_accounting_context
    def post_accrual(
        state: ExecutionPipelineState,
        key: str,
        kind: CashFlowKind,
        currency: str,
        asset_id: str,
        reference: str,
        timestamp: float,
        rates: FxRates = NO_RATES,
    ) -> ExecutionPipelineState:
        """Close ``key``'s accrual and post its sum, rounded once, as a cash flow (FUT-023).

        Nothing is posted for a sum that rounds to nothing at the currency's
        minor unit -- the accrual still closes -- and nothing at all for a key
        with nothing open, so a period posts once.
        """

        open_amount = PortfolioEngine.accrued(state.portfolio, key)
        if open_amount == 0:
            return state
        _require_not_before_last_event(state, timestamp, "An accrual's posting")
        portfolio = PortfolioEngine.close_accrual(
            state.portfolio, key, open_amount, currency, timestamp
        )
        current = evolve(
            state, portfolio=portfolio, id_position=id_position_after(state.id_position)
        )
        posted = to_money(open_amount, currency, portfolio.account.currency_units)
        if posted == 0:
            return current
        flow = CashFlow(kind, open_amount, currency, asset_id, reference)
        return ExecutionPipeline.apply_cash_flow(current, flow, timestamp, rates)

    @staticmethod
    @in_accounting_context
    def apply_split(
        state: ExecutionPipelineState,
        split: Split,
        timestamp: float,
        rates: FxRates = NO_RATES,
    ) -> ExecutionPipelineState:
        """Apply a split, reverse split or stock dividend to the run (ledger ACC-006).

        Everything that counts the asset in units is restated, and nothing
        that values it moves:

        * the position -- quantity times the ratio, the same basis
          (:meth:`~alphalab.portfolio.engine.PortfolioEngine.apply_split`);
        * each strategy's own position, for the targets it measures against;
        * the price the run last observed, divided by the ratio, so the book is
          marked consistently until the asset's next event prices it.

        An order working in the asset is priced and sized in the old units.
        Under simulated routing it is cancelled, as a venue cancels open orders
        at a corporate action, and what it held is freed; a strategy that wants
        it back asks again in the new units. Under external routing the venue
        decides what becomes of its own orders, and says so in its reports, so
        a split is refused while any is working.

        Raises:
            RuntimeValidationError: If ``timestamp`` is before the last event
                the pipeline processed, or orders are working in the asset under
                external routing.
        """

        if state.config.instruments is not None:
            state = _in_effect(state, timestamp)
        _require_not_before_last_event(state, timestamp, "A split")
        _require_adjusted_for(state, split, timestamp)
        working = state.oms.working_orders_for(split.asset_id)
        current = state
        if working:
            if state.config.routing is ExecutionRouting.EXTERNAL:
                raise RuntimeValidationError(
                    f"{len(working)} order(s) are working in {split.asset_id} at the venue. The "
                    "venue decides what becomes of them at a corporate action and reports it; "
                    "apply the split once they are resolved."
                )
            current = _ended_between_records(
                current, working, timestamp, "Its instrument was split."
            )
        portfolio = current.portfolio
        if split.asset_id in portfolio.positions:
            portfolio = PortfolioEngine.apply_split(portfolio, split, timestamp)
        price = current.market_prices.get(split.asset_id)
        current = evolve(
            _split_taken(
                _split_books(current, split.asset_id, split.ratio), split.asset_id, split.ratio
            ),
            allocation=AllocationEngine.apply_split(
                current.allocation, split.asset_id, split.ratio
            ),
            market_prices=(
                current.market_prices
                if price is None
                else _market_prices_with_event(
                    current.market_prices, (split.asset_id, price / split.ratio)
                )
            ),
        )
        return _after_book_change(current, portfolio, timestamp, rates)

    @staticmethod
    @in_accounting_context
    def apply_exchange(
        state: ExecutionPipelineState,
        exchange: HoldingExchange,
        timestamp: float,
        rates: FxRates = NO_RATES,
        *,
        payment_at: float | None = None,
        part: Mapping[str, Decimal] | None = None,
        delivers_at: Mapping[str, float] | None = None,
        delivery: DeliveryConvention | None = None,
    ) -> ExecutionPipelineState:
        """Exchange a holding for other instruments and cash by its declared terms (FUT-021).

        ``payment_at`` is the issuer's payment instant for the cash part and any
        cash in lieu, when it follows the effective one (FUT-025, phase 3): the
        cash is then an entitlement until it, kept out of buying power and of
        settled cash, and paid at it. ``None`` pays it at ``timestamp``.

        ``part``, when given, is the part of the holding exchanged (FUT-030,
        phase 4): each strategy's signed units of it, at most its share, the
        basis apportioned by units; the rest stays held as it was, so the
        alternatives of an elective action are applied each to its electors'
        part. A part that is the whole holding is the holding exchanged whole.

        ``delivers_at`` names the legs delivered after ``timestamp`` (FUT-037,
        phase 5) and their delivery instants: each is its holders' entitlement
        from ``timestamp``, owed until then, under ``delivery`` -- by default
        neither sold nor counted as margin collateral until it arrives.

        Everything is planned before anything moves, and refused whole:

        * each leg's instrument is one the run's registry declares, when it has
          one. A leg the book holds the other side of closes that much of it, at
          the cost it carries: a merger's shares cover the short sold against
          them (v4.5, ADR-0119);
        * each leg's units are the holding's times its ratio -- the whole part
          the book can hold, whole lots or whole units where the run trades them,
          a fraction paid at the leg's declared in-lieu price or refused;
        * the cost basis is apportioned by the declared shares, converted at the
          rate in force into a leg's or the cash part's currency when it differs,
          and the cash part, and any cash in lieu, realizes its share against the
          cash it pays -- received by a long, paid by a short;
        * a contract delivering the exchanged instrument, held or working, must
          declare its adjusted terms effective at this instant, as for a split;
        * an order working in the exchanged instrument is cancelled under
          simulated routing, and refuses the exchange under external routing.

        Each strategy's share of the holding becomes its share of each leg. A
        received holding is marked at its last observed price, or at its basis
        per unit until its first one. The run holding none of the instrument
        moves no position, cash or share; the orders and contracts are still
        checked and handled.

        Raises:
            RuntimeValidationError: If ``timestamp`` is before the last event,
                or any check above fails.
        """

        if state.config.instruments is not None:
            state = _in_effect(state, timestamp)
        _require_not_before_last_event(state, timestamp, "A holding exchange")
        if payment_at is not None and payment_at < timestamp:
            raise RuntimeValidationError(
                f"An exchange effective at {timestamp!r} cannot pay its cash at {payment_at!r}, "
                "before it: a payment follows the entitlement it settles."
            )
        _require_exchange_adjusted(state, exchange, timestamp)
        current = state
        working = state.oms.working_orders_for(exchange.asset_id)
        if working:
            if state.config.routing is ExecutionRouting.EXTERNAL:
                raise RuntimeValidationError(
                    f"{len(working)} order(s) are working in {exchange.asset_id} at the venue, "
                    "which decides what becomes of them at a corporate action; apply the "
                    "exchange once they are resolved."
                )
            current = _ended_between_records(
                current, working, timestamp, "Its instrument was exchanged by its issuer."
            )
        held = current.portfolio.positions.get(exchange.asset_id)
        if held is None or held.quantity == 0:
            current = _exchanged_between(current, exchange, timestamp, rates)
            return _after_book_change(current, current.portfolio, timestamp, rates)
        shares = AllocationEngine.shares_of(current.allocation, exchange.asset_id)
        kept = None
        if part is not None:
            held, kept, shares = _exchanged_part(current, held, shares, part, timestamp)
        plan = _exchange_plan(current, exchange, held, timestamp, rates)
        leg_parts = {
            leg.asset_id: (
                _strategy_parts(given, holding.quantity)
                if (
                    given := tuple(
                        (sid, ACCOUNTING_CONTEXT.multiply(share, leg.ratio))
                        for sid, share in shares
                    )
                )
                else {}
            )
            for leg, holding in plan.legs
        }
        portfolio = PortfolioEngine.apply_exchange(
            current.portfolio,
            exchange.asset_id,
            plan.received,
            plan.retained_basis,
            plan.consideration,
            plan.realized,
            timestamp,
            exchange.reference,
            pays_at=payment_at,
            kept=kept,
            delivers=None
            if not delivers_at
            else {a: (when, leg_parts.get(a, {})) for a, when in delivers_at.items()},
            convention=delivery,
            covers=True,
        )
        allocation = _with_what_it_was_exchanged_for(
            current.allocation, exchange.asset_id, plan.consideration, dict(shares)
        )
        closed = {} if exchange.retained else dict(shares)
        for index, (leg, holding) in enumerate(plan.legs):
            parts = leg_parts[leg.asset_id]
            unit_value = _in_budget_currency(
                current,
                ACCOUNTING_CONTEXT.multiply(holding.price, _multiplier(holding.economics)),
                holding.currency,
                rates,
                timestamp,
            )
            allocation = AllocationEngine.apply_lifecycle(
                allocation,
                exchange.asset_id,
                closed if index == 0 else {},
                leg.asset_id,
                parts,
                unit_value,
            )
        if not plan.legs and closed:
            allocation = AllocationEngine.apply_lifecycle(allocation, exchange.asset_id, closed)
        before = current.portfolio
        current = evolve(current, allocation=allocation, portfolio=portfolio)
        for index, (leg, holding) in enumerate(plan.legs):
            name = f"{holding.asset_id}-{instant_key(timestamp)}-{exchange.reference}-{index}"
            current = _covered(
                current, before, holding, leg_parts[leg.asset_id], timestamp, f"EXCHANGE-{name}"
            )
        return _after_book_change(current, current.portfolio, timestamp, rates)

    @staticmethod
    @in_accounting_context
    def settle_contract(
        state: ExecutionPipelineState,
        settlement: ContractSettlement | ForwardDelivery,
        timestamp: float,
        rates: FxRates = NO_RATES,
    ) -> ExecutionPipelineState:
        """Close every position in an expired contract at its final settlement price (FUT-012).

        The contract must be one the run's registry declares, with a last
        trading instant at or before ``timestamp``, and a future or an option
        -- what settles at expiry -- or a bond, redeemed at maturity at the
        price ``settlement`` states (v4.1.1, FUT-010), or a swap, an FRA or a
        repo, closed at its final payment at the price its terms state (v4.3.0,
        ADR-0065). Then, as at a split, an order still working
        in it is cancelled and what it held freed (refused under external
        routing, where the venue reports what became of its orders); the
        position is closed at the settlement price with no commission, by the
        portfolio's one fill authority, so a future realizes its last variation
        and an option pays its intrinsic value times its multiplier; each
        strategy's share closes with it; a trade record attributes the realized
        P&L to the strategies that held it; the run is marked at the price; and
        risk is resynced and an equity point recorded.

        Settling a contract the run holds no position in only marks it.

        A forward declaring
        :class:`~alphalab.instrument.terms.ForwardContractTerms` (v4.3.0,
        ADR-0066) is settled by a
        :class:`~alphalab.portfolio.corporate_actions.ForwardDelivery`, at or
        after its delivery instant: every position closes at the underlying's
        settlement value less the delivery price, and a physical forward's
        deliverable then moves at that settlement value -- the long pays it and
        so pays the delivery price net, the short delivers and receives it.
        Whether the long can pay for the deliverable is judged after its
        forward has closed, its proceeds counted.

        Raises:
            RuntimeValidationError: If ``timestamp`` is before the last event
                the pipeline processed; the contract is not declared, declares
                no last trading instant, has not expired by ``timestamp``, or is
                not a future or an option; the price is one its economics do not
                admit; or orders are working in it under external routing. For
                a forward: a ContractSettlement is given for one declaring its
                terms, a ForwardDelivery for a contract declaring none, or the
                delivery is before its instant.
        """

        if state.config.instruments is not None:
            state = _in_effect(state, timestamp)
        _require_not_before_last_event(state, timestamp, "A contract settlement")
        asset_id = settlement.asset_id
        registry = state.config.instruments
        record = None if registry is None else registry.record_for(asset_id)
        if record is None:
            raise RuntimeValidationError(
                f"{asset_id} is not declared in this run's instrument registry, so nothing "
                "says it expires or how it settles; a settlement for it is refused."
            )
        named = f"{record.symbol} on {record.exchange}"
        if record.last_trade_at is None:
            raise RuntimeValidationError(
                f"{named} declares no last trading instant: it does not expire, so it is not "
                "settled. Declare InstrumentRecord.last_trade_at for a contract that expires."
            )
        if timestamp < record.last_trade_at:
            raise RuntimeValidationError(
                f"{named} trades until {record.last_trade_at!r}; a settlement at {timestamp!r} "
                "would close positions while the contract still trades."
            )
        economics = economics_for(record.asset_type, record.economics, named)
        forward = record.terms if isinstance(record.terms, ForwardContractTerms) else None
        if forward is not None or isinstance(settlement, ForwardDelivery):
            price, delivered_at = _forward_settlement(forward, settlement, timestamp, named)
        else:
            redeemed = record.asset_type in _REDEEMED
            if economics.settlement not in _EXPIRING and not redeemed:
                raise RuntimeValidationError(
                    f"{named} settles as {economics.settlement.value}: only a future or an "
                    "option is settled at expiry, a bond, a swap, an FRA or a repo at its final "
                    "payment, and a forward at its delivery."
                )
            price = delivered_at = settlement.price
        if price < 0 and not economics.allows_negative_prices:
            raise RuntimeValidationError(
                f"{named} is settled at {price}, which its economics do not admit."
            )
        if isinstance(record.terms, OptionTerms):
            raise RuntimeValidationError(
                f"{named} declares its option terms, so its expiry is resolved from them: give "
                "an OptionExpiry with the underlying's settlement value, not a ContractSettlement "
                "at a price the caller computed."
            )
        delivery = (
            record.terms.deliverable
            if isinstance(record.terms, FutureTerms | ForwardContractTerms)
            and record.terms.settlement is SettlementStyle.PHYSICAL
            else None
        )

        working = state.oms.working_orders_for(asset_id)
        current = state
        if working:
            if state.config.routing is ExecutionRouting.EXTERNAL:
                raise RuntimeValidationError(
                    f"{len(working)} order(s) are working in {named} at the venue. The venue "
                    "reports what became of them at expiry; settle the contract once they are "
                    "resolved."
                )
            current = _ended_between_records(current, working, timestamp, "The contract settled.")

        portfolio = current.portfolio
        position = portfolio.positions.get(asset_id)
        signed_shares = AllocationEngine.shares_of(current.allocation, asset_id)
        if (
            delivery is not None
            and forward is None
            and position is not None
            and position.quantity != 0
        ):
            # Checked before anything moves: a delivery the book cannot take is
            # refused whole, not half-applied. A forward's is checked by the
            # delivery itself, after its close, whose proceeds pay towards it.
            _require_deliverable(
                current,
                record,
                delivery,
                delivery.units * position.quantity,
                delivered_at,
                economics.multiplier,
                timestamp,
            )
        allocation, shares = AllocationEngine.settle_asset(
            _with_what_it_paid(
                current.allocation, asset_id, _settlement_currency_for(current, asset_id),
                economics.worth(price), signed_shares,
            ),
            asset_id,
        )  # fmt: skip
        current = evolve(
            current,
            allocation=allocation,
            market_prices=_market_prices_with_event(current.market_prices, (asset_id, price)),
        )
        record_of_settlement: TradeRecord | None = None
        if position is not None and position.quantity != 0:
            before = len(portfolio.events)
            opened_at = position.opened_at
            portfolio = PortfolioEngine.apply_fill(
                portfolio,
                asset_id,
                -position.quantity,
                price,
                Decimal("0"),
                timestamp,
                position.currency,
                economics=economics,
                final_settlement=True,
                settles_at=_settles_at(current, asset_id, timestamp),
            )
            realized = Decimal("0.00")
            for event in portfolio.events[before:]:
                if isinstance(event, PositionReduced | PositionClosed):
                    realized = event.realized_pnl
                    break
            record_of_settlement = TradeRecord(
                # Derived, not drawn from the run's identifier stream.
                trade_id=f"SETTLEMENT-{asset_id}-{instant_key(timestamp)}",
                asset_id=asset_id,
                sector_id=_sector_for(current, asset_id),
                realized_pnl=realized,
                notional_value=_recorded_notional(economics, position.quantity.copy_abs(), price),
                holding_period_seconds=(
                    None if opened_at is None else seconds_between(opened_at, timestamp)
                ),
                contributions=shares,
            )
        if record_of_settlement is not None:
            current = evolve(
                current, trade_records=current.trade_records.append(record_of_settlement)
            )
        if delivery is not None and position is not None and position.quantity != 0:
            # A physically settled future: the long takes the deliverable and
            # pays the final price for it, the short delivers and receives it. A
            # physical forward's deliverable moves at the underlying's
            # settlement value, which the forward's close has netted to its
            # delivery price.
            current = _deliver(
                evolve(current, portfolio=portfolio),
                record,
                delivery,
                {sid: delivery.units * held for sid, held in signed_shares},
                delivery.units * position.quantity,
                delivered_at,
                economics.multiplier,
                timestamp,
                rates,
                f"DELIVERY-{asset_id}-{instant_key(timestamp)}",
            )
            portfolio = current.portfolio
        elif delivery is not None:
            takes = dict(signed_shares)
            current = _delivered_between(
                current, record, delivery, takes, delivered_at, economics.multiplier, timestamp,
                rates,
            )  # fmt: skip
        return _after_book_change(current, portfolio, timestamp, rates)

    @staticmethod
    @in_accounting_context
    def exercise(
        state: ExecutionPipelineState,
        exercise: Exercise,
        timestamp: float,
        rates: FxRates = NO_RATES,
        *,
        part: Mapping[str, Decimal] | None = None,
    ) -> ExecutionPipelineState:
        """Exercise ``exercise.contracts`` of a long option at ``timestamp`` (v4.1.1, FUT-013).

        The option's :class:`~alphalab.instrument.terms.OptionTerms` decide what
        happens: inside its exercise window -- any instant to expiry for an
        American contract, from the last trading instant to expiry for a European
        one -- a cash-settled contract pays its intrinsic value against the
        settlement value the instruction carries, and a physically settled one
        delivers its deliverable against the strike: a call takes it and pays
        ``strike x multiplier`` a contract, a put delivers it and receives that.
        Every movement goes through the portfolio's one fill authority, the
        exercised contracts closed at what they pay (nothing, when they deliver),
        and each strategy's share of the position closes and receives its share
        of the delivery. The engine carries out the instruction; whether
        exercising was wise is the holder's question.

        ``part`` says whose contracts they were, when it is known (v4.5, ADR-0139): each
        strategy's, no more than it holds, and all of them together the whole.

        Raises:
            RuntimeValidationError: If ``timestamp`` is before the last event;
                the option is undeclared or declares no terms; the instant is
                outside its exercise window; the book is not long that many
                contracts; orders work in it; a cash-settled exercise carries no
                settlement value or a physical one carries one; or the delivery
                cannot be taken -- see :meth:`expire_option`.
        """

        if state.config.instruments is not None:
            state = _in_effect(state, timestamp)
        record, terms, economics, named = _declared_option(state, exercise.asset_id, timestamp)
        _require_in_window(record, terms, timestamp, named, "exercised")
        _require_no_working_orders(state, exercise.asset_id, named, "exercised")
        held = _held(state, exercise.asset_id)
        if held < exercise.contracts:
            raise RuntimeValidationError(
                f"{exercise.contracts} contracts of {named} cannot be exercised: the book is "
                f"{held} of them, and only a long position is exercised."
            )
        return _resolve_option(
            state,
            record,
            terms,
            economics,
            exercise.contracts,
            exercise.underlying_value,
            timestamp,
            rates,
            f"EXERCISE-{exercise.asset_id}-{instant_key(timestamp)}-{exercise.reference}",
            None
            if part is None
            else _parts_exercised(state, exercise.asset_id, exercise.contracts, part, named),
            instructed=True,
        )

    @staticmethod
    @in_accounting_context
    def assign(
        state: ExecutionPipelineState,
        assignment: Assignment,
        timestamp: float,
        rates: FxRates = NO_RATES,
    ) -> ExecutionPipelineState:
        """Assign ``assignment.contracts`` of a short option at ``timestamp`` (v4.1.1, FUT-013).

        The mirror of :meth:`exercise`, from the writer's side: a cash-settled
        contract pays out its intrinsic value; a physically settled call
        delivers the deliverable and receives the strike, a put takes it and
        pays the strike. Assignment is an input, never drawn -- see
        :class:`~alphalab.portfolio.corporate_actions.Assignment`.

        Raises:
            RuntimeValidationError: As :meth:`exercise`, with "short" for "long".
        """

        if state.config.instruments is not None:
            state = _in_effect(state, timestamp)
        record, terms, economics, named = _declared_option(state, assignment.asset_id, timestamp)
        _require_in_window(record, terms, timestamp, named, "assigned")
        _require_no_working_orders(state, assignment.asset_id, named, "assigned")
        held = _held(state, assignment.asset_id)
        if -held < assignment.contracts:
            raise RuntimeValidationError(
                f"{assignment.contracts} contracts of {named} cannot be assigned: the book is "
                f"{held} of them, and only a short position is assigned."
            )
        return _resolve_option(
            state,
            record,
            terms,
            economics,
            -assignment.contracts,
            assignment.underlying_value,
            timestamp,
            rates,
            f"ASSIGNMENT-{assignment.asset_id}-{instant_key(timestamp)}-{assignment.reference}",
        )

    @staticmethod
    @in_accounting_context
    def fix_ndf(
        state: ExecutionPipelineState,
        asset_id: str,
        fixing: FxRate,
        timestamp: float,
        rates: FxRates = NO_RATES,
        *,
        needed: bool = True,
    ) -> ExecutionPipelineState:
        """Fix every open NDF in ``asset_id`` that fixes on ``fixing``'s day (v4.3.0, ADR-0067).

        The fixing is a supplied rate with its provenance. It is quoted base to
        quote, as the pair is, and never inverted or crossed (AC-17). It comes
        from the source the deals name, true at an instant of their fixing date
        by the listing venue's calendar, and no later than ``timestamp``. Each
        deal it fixes is owed the difference from its rate, in its settlement
        currency, pending to its value date
        (:meth:`~alphalab.portfolio.engine.PortfolioEngine.fix_ndf`).

        A caller that supplies every rate a source publishes, and does not know which a
        strategy's deals are waiting for, says a rate is not ``needed``: one that no open deal
        fixes on then leaves the state as it was (v4.5, V45-F62).

        Raises:
            RuntimeValidationError: If ``timestamp`` is before the last event;
                ``asset_id`` is not a declared NDF; the rate is of another pair,
                from another source, or true after ``timestamp``; no open deal
                fixes on its day, and one was ``needed``; or a deal it would fix has
                reached its value date.
        """

        _require_not_before_last_event(state, timestamp, "An NDF's fixing")
        record = _fx_record(state, asset_id)
        terms = None if record is None else record.terms
        if record is None or not isinstance(terms, FxTerms) or terms.kind is not FxKind.NDF:
            raise RuntimeValidationError(
                f"{asset_id} is not an NDF this run's registry declares: nothing says how a "
                "fixing settles it."
            )
        assert terms.fixing is not None  # FxTerms requires an NDF's
        named = f"{record.symbol} on {record.exchange}"
        if (fixing.base, fixing.quote) != (terms.base, terms.quote):
            raise RuntimeValidationError(
                f"{named} fixes {terms.base}/{terms.quote}, and the rate supplied is "
                f"{fixing.base}/{fixing.quote}: a fixing is never inverted or crossed (AC-17)."
            )
        if fixing.source != terms.fixing.source:
            raise RuntimeValidationError(
                f"{named} fixes at {terms.fixing.source!r}, and the rate supplied is from "
                f"{fixing.source!r}: a fixing comes from the source the deal names."
            )
        if fixing.as_of > timestamp:
            raise RuntimeValidationError(
                f"The fixing supplied for {named} is true at {fixing.as_of!r}, after "
                f"{timestamp!r}: a fixing is not known before it is made."
            )
        venue = state.config.calendars.calendar_for(record.exchange)
        if venue is None:
            raise RuntimeValidationError(
                f"No calendar is declared for {record.exchange}, so no day can be read from "
                f"the fixing supplied for {named}."
            )
        day = venue.trading_day_of(fixing.as_of) or venue.local_datetime(fixing.as_of).date()
        portfolio = state.portfolio
        due = [e for e in portfolio.unsettled if e.asset_id == asset_id and e.fixes_on == day]
        if not due and not needed:
            return state
        if not due:
            raise RuntimeValidationError(
                f"No open NDF in {named} fixes on {day.isoformat()}, the day the rate supplied "
                "is true: a fixing is a rate of its deals' fixing date, and one of another day "
                "is refused."
            )
        wanted = {entry.transaction_id for entry in due}
        deals = {
            t.transaction_id: t
            for t in portfolio.ledger.by_asset(asset_id)
            if t.transaction_id in wanted
        }
        for entry in due:
            if entry.settles_at <= timestamp:
                raise RuntimeValidationError(
                    f"{named}'s NDF deal {entry.transaction_id} reached its value date at "
                    f"{entry.settles_at!r} unfixed, and is not fixed after it."
                )
            portfolio = PortfolioEngine.fix_ndf(
                portfolio,
                deals[entry.transaction_id],
                fixing.rate,
                fixing.source,
                fixing.as_of,
                timestamp,
            )
        state = evolve(state, allocation=_with_what_a_fixing_paid(state, portfolio, asset_id))
        return _after_book_change(state, portfolio, timestamp, rates)

    @staticmethod
    @in_accounting_context
    def expire_option(
        state: ExecutionPipelineState,
        expiry: OptionExpiry,
        timestamp: float,
        rates: FxRates = NO_RATES,
    ) -> ExecutionPipelineState:
        """Resolve every open position in an option at its expiry (v4.1.1, FUT-013).

        At or after the contract's ``expires_at``, against the underlying's
        settlement value: orders still working in it are cancelled, as at a
        settlement; then, if its automatic-exercise rule exercises at that value,
        a long position is exercised and a short one assigned -- in cash or by
        delivery, by its terms -- and otherwise the position is closed at
        nothing. A contract with no rule exercises nothing it was not instructed
        to. The option is marked at its intrinsic value.

        A delivery the book cannot take is refused rather than booked: a
        deliverable the registry does not declare, or one priced in another
        currency than the strike; a delivery leaving the book short when the
        run does not allow shorting; or a payment leaving the cash it is paid
        in below zero -- no financing of a delivery is modelled.

        Raises:
            RuntimeValidationError: If ``timestamp`` is before the last event or
                before the contract expires; the option is undeclared or declares
                no terms; orders work in it under external routing; or the
                delivery cannot be taken.
        """

        if state.config.instruments is not None:
            state = _in_effect(state, timestamp)
        record, terms, economics, named = _declared_option(state, expiry.asset_id, timestamp)
        if timestamp < terms.expires_at:
            raise RuntimeValidationError(
                f"{named} expires at {terms.expires_at!r}; an expiry at {timestamp!r} would "
                "resolve it while it can still be exercised."
            )
        current = state
        working = state.oms.working_orders_for(expiry.asset_id)
        if working:
            if state.config.routing is ExecutionRouting.EXTERNAL:
                raise RuntimeValidationError(
                    f"{len(working)} order(s) are working in {named} at the venue; resolve them "
                    "before its expiry is."
                )
            current = _ended_between_records(current, working, timestamp, "The contract expired.")
        packaged = bool(terms.basket) or terms.cash_per_contract != 0
        if packaged:
            if expiry.underlying_value is not None:
                raise RuntimeValidationError(
                    f"{named} expires against a package of {len(terms.deliverables)} "
                    "deliverables; one underlying value cannot state it, and its components "
                    "are valued at the prices the run has observed for them."
                )
            values, multipliers = _package_values(state, record, terms, timestamp)
            intrinsic = terms.basket_intrinsic(values, multipliers, economics.multiplier)
        else:
            if expiry.underlying_value is None:
                raise RuntimeValidationError(
                    f"{named} expires against its deliverable's settlement value, which the "
                    "expiry does not state."
                )
            _require_settlement_value(state, terms, expiry.underlying_value, named)
            intrinsic = terms.intrinsic(
                expiry.underlying_value,
                economics.multiplier,
                _deliverable_multiplier(state, record, terms.deliverable),
            )
        current = evolve(
            current,
            market_prices=_market_prices_with_event(
                current.market_prices, (expiry.asset_id, intrinsic)
            ),
        )
        held = _held(current, expiry.asset_id)
        rule = terms.automatic_exercise
        if held == 0:
            exercised = rule is not None and rule.exercises(intrinsic)
            return _expired_between(
                current, record, terms, economics, intrinsic, exercised, timestamp, rates
            )
        if rule is not None and rule.exercises(intrinsic):
            return _resolve_option(
                current,
                record,
                terms,
                economics,
                held,
                expiry.underlying_value
                if terms.settlement is SettlementStyle.CASH and not packaged
                else None,
                timestamp,
                rates,
                f"EXPIRY-{expiry.asset_id}-{instant_key(timestamp)}",
            )
        # Not exercised: the contract expires and is worth nothing.
        shares = _strategy_parts(
            AllocationEngine.shares_of(current.allocation, expiry.asset_id), held
        )
        current = evolve(
            current,
            allocation=AllocationEngine.apply_lifecycle(
                current.allocation, expiry.asset_id, shares
            ),
        )
        current = _lifecycle_fill(
            current,
            expiry.asset_id,
            -held,
            Decimal("0"),
            timestamp,
            record.currency,
            economics,
            shares,
            f"EXPIRY-{expiry.asset_id}-{instant_key(timestamp)}",
        )
        return _after_book_change(current, current.portfolio, timestamp, rates)

    @staticmethod
    @in_accounting_context
    def compile_analytics(
        state: ExecutionPipelineState,
        timestamp: float,
        years_elapsed: float | None = None,
        risk_free_rate: float = 0.0,
        periods_per_year: float | None = None,
    ) -> ExecutionPipelineState:
        """Compile analytics from portfolio snapshots and execution trade records.

        ``years_elapsed`` and ``periods_per_year`` are derived from the equity
        curve when ``None``; see
        :meth:`~alphalab.analytics.engine.AnalyticsEngine.compile_report`.
        """

        analytics = AnalyticsEngine.compile_report(
            state.analytics,
            state.portfolio_snapshots,
            state.trade_records,
            timestamp,
            years_elapsed,
            risk_free_rate,
            periods_per_year,
        )
        return evolve(state, analytics=analytics, id_position=id_position_after(state.id_position))


#: The event step and the step's marking without their own switch of decimal
#: context, for a caller whose context is already the accounting one and that
#: no user code has changed: :meth:`ExecutionPipeline.process_record` and
#: :meth:`ExecutionPipeline.process_quote` (v4.3, WS-15, TD-137).
_process_market_event = unpinned(ExecutionPipeline.process_market_event)
_mark_changed = unpinned(PortfolioEngine.mark_changed)


def borrow_claims(
    state: ExecutionPipelineState, asset_id: str, at: float
) -> tuple[BorrowClaim, ...]:
    """Each short strategy's claim on ``asset_id``'s borrow at ``at`` (FUT-035, phase 4).

    By the borrow entry in effect then: under one locating per strategy, what is
    located for each and what each draws on what is shared; under the book's
    borrow, every short drawing on it. Ordered by strategy; empty for an
    instrument with no declared borrow or no short strategy.
    """

    record = _declared(state, asset_id)
    entry = None if record is None or record.borrow is None else record.borrow.in_effect(at)
    if record is None or record.borrow is None:
        return ()
    held = _strategy_shorts(state, asset_id)
    shorts = {sid: -h for sid, h in sorted(held.items()) if h < 0}
    total = sum(shorts.values(), Decimal("0"))
    ctx = ACCOUNTING_CONTEXT
    claims = []
    for sid, short in shorts.items():
        located = Decimal("0") if entry is None else entry.allocated(sid)
        claims.append(
            BorrowClaim(
                sid,
                short,
                located,
                max(Decimal("0"), ctx.subtract(short, located)),
                ctx.divide(short, total),
            )
        )
    return tuple(claims)


def wants_slices(strategies: StrategyRuntimeState) -> bool:
    """Whether any running strategy subscribed to slices defines ``on_slice`` (EXE-004).

    What decides whether closing a slice does anything at all: a run none of
    whose strategies would receive one builds no context, dispatches nothing and
    records nothing, and is exactly the run it was before slices existed.
    """

    held = strategies.strategies
    # any() over the reach, in its order, without the generator (v4.3, WS-15,
    # TD-144): asked before every record.
    for strategy_id in strategies.reach.reaching(Topic.SLICES):
        if held[strategy_id].status is StrategyStatus.RUNNING and defines_on_slice(
            held[strategy_id].instance
        ):
            return True
    return False
