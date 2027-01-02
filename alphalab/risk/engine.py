"""Pure functional Risk Engine controlling order approvals."""

from collections.abc import Mapping
from decimal import Decimal
from typing import Final

from alphalab.common.arithmetic import in_accounting_context
from alphalab.common.evolve import evolve
from alphalab.common.ids import _new_id_text
from alphalab.core.order_request import OrderRequest
from alphalab.risk.checks import (
    check_buying_power,
    check_classification,
    check_currencies,
    check_daily_loss,
    check_drawdown,
    check_exposure,
    check_instrument_limit,
    check_leverage,
    check_margin,
    check_net_exposure,
    check_order_size,
    check_position_limit,
    daily_loss_breach,
    drawdown_breach,
)
from alphalab.risk.decision import RiskDecision
from alphalab.risk.events import (
    ExposureUpdated,
    MarginUpdated,
    RiskApproved,
    RiskCheckStarted,
    RiskRejected,
)
from alphalab.risk.exposure import ExposureStatus
from alphalab.risk.limits import DailyLossLimit, RiskLimits
from alphalab.risk.margin import MarginStatus
from alphalab.risk.models import RiskViolation
from alphalab.risk.projection import (
    NO_WORKING_ORDERS,
    BucketExposure,
    CurrencyExposure,
    RiskProjection,
    WorkingExposure,
    project,
)
from alphalab.risk.state import RiskState
from alphalab.risk.validation import validate_order_request

#: No money, at the cent: the floor of buying power and of a day's loss -- one
#: value, not a literal parsed on every refresh (v4.3, WS-15).
_ZERO_MONEY: Final = Decimal("0.00")

#: The last trading day a daily loss limit named: the limit, the instant, and the
#: day's ISO text -- replaced whole, so a reader sees one answer or the next.
_LAST_DAY: tuple[DailyLossLimit | None, float, str] = (None, 0.0, "")


class RiskEngine:
    """Stateless engine responsible for generating deterministic risk decisions."""

    #: An identifier's text, minted in one call: a record mints some twenty, and a
    #: method of its own was a frame each (v4.4, FUT-054).
    _create_id = staticmethod(_new_id_text)

    @staticmethod
    def reset(limits: RiskLimits) -> RiskState:
        """Returns a fresh risk state initialized with provided limits."""
        return RiskState(active_limits=limits)

    @staticmethod
    @in_accounting_context
    def evaluate(
        state: RiskState,
        request: OrderRequest,
        timestamp: float,
        *,
        position: Decimal = Decimal("0"),
        price: Decimal | None = None,
        working: Mapping[str, WorkingExposure] = NO_WORKING_ORDERS,
        buckets: tuple[BucketExposure, ...] = (),
        charge: Decimal | None = None,
        margin: tuple[Decimal, Decimal] | None = None,
        payment: tuple[Decimal, Decimal] | None = None,
        lent: Decimal | None = None,
        dealt: Decimal = Decimal("0"),
        currencies: tuple[CurrencyExposure, ...] = (),
        beside: Decimal = Decimal("0"),
    ) -> tuple[RiskState, RiskDecision]:
        """Judge ``request`` against every limit, on the book it would leave.

        Args:
            state: The gate's view of the book, every figure in the base
                currency.
            request: The order.
            timestamp: When it is judged.
            position: The asset's current signed filled quantity.
            price: The order's price in the base currency; the request's own
                price when ``None`` (a single-currency book).
            working: Every asset with working orders, and what they commit. See
                :mod:`alphalab.risk.projection`.
            buckets: The bucket the order's instrument is in along each
                dimension a :class:`~alphalab.risk.limits.ClassificationLimit`
                names, before and after the order. Empty when none is limited.
            charge: What a unit of the order's growth spends of buying power,
                when that is not ``price``: a margined future's initial
                requirement (FUT-017). See :func:`~alphalab.risk.projection.project`.
            margin: The declared margin model's initial requirement and margin
                equity after the order, which the margin limit reads in place of
                gross exposure over net asset value (FUT-019).
            payment: What the order pays in cash when it fills, and the cash there
                is to pay it. Buying power is charged for what an order adds to a
                position, and a purchase past a short pays for the cover as well
                (v4.4, V44-F23). ``None`` asks only the charge.
            lent: What the account's holdings let it commit to margin beyond its
                cash, for an order charged its margin (v4.4, V44-F55): drawn on
                only when the cash is not enough. ``None`` is nothing.
            dealt: What a currency pair's open deals net to, in its base, which no position
                holds: what the instrument's own limits count with it (v4.5, ADR-0123).
            currencies: What the account has net of each limited currency the order deals in,
                before and after it. Empty when none is limited.
            beside: What the other legs of its package are worth, signed, which fill with it or
                not at all: a limit on net exposure counts them (v4.5, ADR-0106).
        """

        validate_order_request(request)

        start_event = RiskCheckStarted(RiskEngine._create_id(), timestamp, request)

        projection = project(
            state,
            request,
            position=position,
            price=request.price if price is None else price,
            working=working,
            charge=charge,
            margin=margin,
            payment=payment,
            lent=lent,
            dealt=dealt,
            beside=beside,
        )

        limits = state.active_limits
        own = limits.limit_of(request.asset_id) if limits.instruments else None
        checks = (
            check_order_size(request, state, projection),
            check_position_limit(request, state, projection),
            check_margin(request, state, projection),
            check_exposure(request, state, projection),
            check_net_exposure(request, state, projection),
            check_drawdown(state, projection),
            check_buying_power(request, state, projection),
            check_daily_loss(state, projection),
            check_leverage(request, state, projection),
            check_classification(state, projection, buckets) if buckets else None,
            *(() if own is None else check_instrument_limit(request, own, projection)),
            *(check_currencies(state, projection, currencies) if currencies else ()),
        )
        violations = tuple([result for result in checks if result is not None])
        breaches = RiskEngine.breaches(state)

        decision_id = RiskEngine._create_id()

        if violations:
            decision = RiskEngine.reject(
                decision_id, request, timestamp, violations, state, breaches
            )
            reject_event = RiskRejected(
                RiskEngine._create_id(), timestamp, decision_id, request.order_id, decision.reason
            )
            events = state.events.extend((start_event, reject_event))
        else:
            decision = RiskEngine.approve(
                decision_id, request, timestamp, state, projection, breaches
            )
            approve_event = RiskApproved(
                RiskEngine._create_id(), timestamp, decision_id, request.order_id
            )
            events = state.events.extend((start_event, approve_event))

        new_state = evolve(
            state,
            history=state.history.append(decision),
            events=events,
        )
        return new_state, decision

    @staticmethod
    def breaches(state: RiskState) -> tuple[RiskViolation, ...]:
        """The account-level limits the account is currently in breach of."""

        # Both asked, in this order, then the present ones kept -- what the tuple
        # of a generator over the pair gave, without the generator (v4.3, WS-15,
        # TD-144).
        drawdown = drawdown_breach(state)
        daily = daily_loss_breach(state)
        if drawdown is None:
            return () if daily is None else (daily,)
        return (drawdown,) if daily is None else (drawdown, daily)

    @staticmethod
    def approve(
        decision_id: str,
        request: OrderRequest,
        timestamp: float,
        state: RiskState,
        projection: RiskProjection | None = None,
        breaches: tuple[RiskViolation, ...] = (),
    ) -> RiskDecision:
        """Constructs an approved Risk Decision.

        ``required_margin`` is what the order commits of buying power: the value
        of the part that grows a position, taken from ``projection``. Without
        one it is the order's full notional, which is what the gate charged
        every order until v3.10.
        """

        committed = (
            projection.increasing_notional if projection is not None else request.notional_value
        )
        available = (
            projection.available_buying_power if projection is not None else state.buying_power
        )
        return RiskDecision(
            decision_id,
            timestamp,
            request.order_id,
            True,  # approved
            "All risk checks passed.",  # reason
            (),  # violations
            committed,  # required_margin
            available - committed,  # remaining_buying_power
            state.exposure,
            breaches,
        )

    @staticmethod
    def reject(
        decision_id: str,
        request: OrderRequest,
        timestamp: float,
        violations: tuple[RiskViolation, ...],
        state: RiskState,
        breaches: tuple[RiskViolation, ...] = (),
    ) -> RiskDecision:
        """Constructs a rejected Risk Decision containing constraint violations."""
        reason = f"Rejected due to {len(violations)} constraint violations."
        return RiskDecision(
            decision_id=decision_id,
            timestamp=timestamp,
            order_id=request.order_id,
            approved=False,
            reason=reason,
            violations=violations,
            required_margin=state.margin.margin_used,
            remaining_buying_power=state.buying_power,
            exposure=state.exposure,
            breaches=breaches,
        )

    @staticmethod
    @in_accounting_context
    def mark(state: RiskState, *, nav: Decimal, cash: Decimal, timestamp: float) -> RiskState:
        """Record the book's net asset value and cash at ``timestamp``.

        Moves the high-water mark, and maintains the daily loss against the
        trading day the :class:`~alphalab.risk.limits.DailyLossLimit` declares:
        when ``timestamp`` falls in a new trading day, that day starts from the
        value the book closed the previous one at (its first mark, the first
        time). The daily loss is how far NAV has fallen since, never negative.
        With no daily loss limit there is no day to measure and it stays zero.

        Buying power is the cash available, never negative.
        """

        daily_loss, trading_day, day_start = _day_after(state, nav, timestamp)
        return evolve(
            state,
            cash=cash,
            buying_power=max(_ZERO_MONEY, cash),
            current_nav=nav,
            peak_nav=max(state.peak_nav, nav),
            daily_loss=daily_loss,
            trading_day=trading_day,
            day_start_nav=day_start,
        )

    @staticmethod
    @in_accounting_context
    def refresh(
        state: RiskState,
        *,
        exposure: ExposureStatus,
        margin: MarginStatus,
        nav: Decimal,
        cash: Decimal,
        timestamp: float,
    ) -> RiskState:
        """Integrate an exposure and a margin snapshot, then mark the book, as one transition.

        The state :meth:`update_exposure`, :meth:`update_margin` and :meth:`mark`
        give in turn, built once rather than three times (v4.3, TD-112): the
        exposure's event is minted and recorded first, the margin's second, and
        the mark's figures are those it would compute, since neither update
        changes what it reads. How a pipeline refreshes its risk state from a
        marked book, on every event and every fill.

        While an instant is open (:attr:`~alphalab.risk.state.RiskState.instant_open`) some of
        the book is marked at it and some is not. What the account is worth, the most it has
        been and the day's loss stay as the last whole instant left them (v4.5, ADR-0127).
        """

        exposure_event = ExposureUpdated(
            RiskEngine._create_id(), timestamp, exposure.gross_exposure, exposure.net_exposure
        )
        margin_event = MarginUpdated(
            RiskEngine._create_id(), timestamp, margin.margin_used, margin.available_margin
        )
        if state.instant_open:
            return evolve(
                state,
                exposure=exposure,
                margin=margin,
                events=state.events.extend((exposure_event, margin_event)),
                cash=cash,
                buying_power=max(_ZERO_MONEY, cash),
            )
        daily_loss, trading_day, day_start = _day_after(state, nav, timestamp)
        return evolve(
            state,
            exposure=exposure,
            margin=margin,
            events=state.events.extend((exposure_event, margin_event)),
            cash=cash,
            buying_power=max(_ZERO_MONEY, cash),
            current_nav=nav,
            peak_nav=max(state.peak_nav, nav),
            daily_loss=daily_loss,
            trading_day=trading_day,
            day_start_nav=day_start,
        )

    @staticmethod
    def update_margin(state: RiskState, margin: MarginStatus, timestamp: float) -> RiskState:
        """Integrates a new margin snapshot from the Portfolio Engine."""
        event = MarginUpdated(
            RiskEngine._create_id(), timestamp, margin.margin_used, margin.available_margin
        )
        return evolve(
            state,
            margin=margin,
            events=state.events.append(event),
        )

    @staticmethod
    def update_exposure(state: RiskState, exposure: ExposureStatus, timestamp: float) -> RiskState:
        """Integrates a new exposure snapshot from the Portfolio Engine."""
        event = ExposureUpdated(
            RiskEngine._create_id(), timestamp, exposure.gross_exposure, exposure.net_exposure
        )
        return evolve(
            state,
            exposure=exposure,
            events=state.events.append(event),
        )


def _day_after(
    state: RiskState, nav: Decimal, timestamp: float
) -> tuple[Decimal, str | None, Decimal | None]:
    """A mark's daily loss, trading day and the day's starting value, at ``timestamp``.

    What :meth:`RiskEngine.mark` records, read from the state before the mark:
    in a new trading day, the day starts from the value the book closed the
    previous one at (its first mark, the first time). Called in the accounting
    context, as the mark is.
    """

    global _LAST_DAY
    limit = state.active_limits.daily_loss
    trading_day = state.trading_day
    day_start = state.day_start_nav
    daily_loss = _ZERO_MONEY
    if limit is not None:
        # The same limit at the same instant names the same day: a step's resync
        # after a fill asks what its first asked, and every record of one instant
        # asks alike (v4.3, WS-15, TD-140).
        last = _LAST_DAY
        if last[0] is limit and last[1] == timestamp:
            today = last[2]
        else:
            today = limit.trading_day(timestamp).isoformat()
            _LAST_DAY = (limit, timestamp, today)
        if trading_day != today:
            day_start = state.current_nav if trading_day is not None else nav
            trading_day = today
        assert day_start is not None  # set with the trading day, just above
        daily_loss = max(_ZERO_MONEY, day_start - nav)
    return daily_loss, trading_day, day_start
