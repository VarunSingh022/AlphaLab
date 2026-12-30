"""Fill policies: how a venue responds to one order at one market event.

The execution engine simulates *a* fill it is told to produce. What it is never
asked is whether that fill should happen at all, in full, or at that size --
until v2.2 the caller passed a fixed :class:`~alphalab.execution.fill.FillStatus`
that applied to every order on the event, which is fine for a test that scripts
one outcome and useless for a backtest that must decide per order.

A :class:`FillPolicy` is that decision, and nothing else. It reads a
:class:`LiquidityContext` -- what was asked for, at what price, against what the
venue had available -- and returns a :class:`FillDecision`. It never touches
state, so the same policy drives a backtest and a replay identically, and a run
is reproducible from its configuration.

Policies deliberately depend on nothing but :mod:`alphalab.core`: the pipeline
projects the order and the market event into a context, so a policy never needs
to know how an order or a quote is modelled.

One price, or several (v4.4, ADR-0086)
--------------------------------------
A fill policy sizes a fill at one price -- the event's -- from the size shown
there. A book displays more than one price, and an order larger than the best
takes the next. A policy that defines :meth:`BookFillPolicy.walk` is asked that
instead: which of the displayed prices an order takes, and how much at each.
:class:`BookWalkFill` is the one AlphaLab ships. Every other policy is asked what
it always was.
"""

import math
from dataclasses import dataclass
from decimal import ROUND_DOWN, Decimal
from enum import StrEnum
from typing import ClassVar, Protocol

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.evolve import slot_init
from alphalab.core.enums import Side
from alphalab.execution.exceptions import ExecutionValidationError
from alphalab.execution.fill import FillStatus

_ZERO = Decimal("0")


class FillTiming(StrEnum):
    """When a simulated order fills, relative to the event that decided it.

    Recorded with every run and its results, because it decides how optimistic
    they are (ledger EXE-001).
    """

    #: At the price and instant of the event whose observation produced the
    #: order -- the bar close or quote midpoint the strategy has just seen. No
    #: real order trades at the price that triggered it, so this is optimistic by
    #: construction. It is what every simulated run did before v3.10, and stays
    #: the default so that a v3.9 run means what it meant. An order in an
    #: instrument other than the event's meets what its own last showed.
    SAME_EVENT = "same_event"
    #: The order works until its asset's next market event and fills at that
    #: event's price and instant -- for bars, the next bar's close. The strategy
    #: decides on one observation and trades on the next: no look-ahead, at the
    #: cost of one event's delay. It gets one attempt there, as a same-event
    #: order gets one at its event; what a partial fill leaves is withdrawn. The
    #: next event may be of the same instant: decided at one instrument's close,
    #: an order in another meets that one's bar of the same close, if it comes
    #: after.
    NEXT_EVENT = "next_event"
    #: As ``NEXT_EVENT``, but a market order's turn at a bar fills at the bar's
    #: **open**, where ``NEXT_EVENT`` fills it at the close (v4.3, ADR-0060):
    #: what an order sent after one close meets at the next open, a gap
    #: included. The fill is recorded at the instant of the event that delivered
    #: the bar, as an ``OPG`` auction fill is. Every other order kind already
    #: meets the next bar from its open under ``NEXT_EVENT`` and is unchanged;
    #: at a quote, trade or tick the turn is ``NEXT_EVENT``'s. With a trading
    #: calendar declared for the order's listing venue, an intraday bar outside
    #: the venue's sessions gives no working order its turn, so an order decided
    #: after a session's last bar fills at the next session's first bar's open.
    #: The open is one that came after the decision (v4.4): a bar that closed as
    #: the order was decided gives it no turn, and one that opened before then --
    #: decided inside it, at a quote, a timer or a finer bar -- fills it at the
    #: close. Declare a calendar and a daily bar opens with its venue's session;
    #: without one, a decision inside its day is taken to be after its open.
    #: Like ``NEXT_EVENT`` it governs simulated orders: an execution plan's
    #: children are worked at the events their algorithm schedules.
    NEXT_OPEN = "next_open"


class LatencyPricing(StrEnum):
    """What a run's latency model does to a simulated order (v4.3, ADR-0060).

    Recorded with the run, its snapshot -- only when not the default -- and its
    results, because it decides whether latency costs anything.
    """

    #: The latency model moves the fill's timestamp and nothing else: the order
    #: meets the market at the price its fill timing gives it, and the fill is
    #: stamped that long after. What every run did before v4.3, and the default.
    STAMP = "stamp"
    #: An order cannot meet the market before its latency has passed. Its first
    #: turn is its asset's first event at or after the decision instant plus the
    #: latency model's draw for the order, and the fill is stamped at that event,
    #: since the latency was spent waiting for it; events before then pass the
    #: order by, and a same-event order with no latency trades at its event as
    #: before. The turn is the run's fill timing's -- at a bar a market order
    #: fills at the open under ``NEXT_OPEN``, at the close otherwise -- except at
    #: an intraday bar the latency ended within: the order was not in the market
    #: at its open or through its range, so it meets the bar's close alone, as an
    #: order placed at that bar does. A daily-or-longer bar is a session, met
    #: from its open: its interval holds the break between sessions, and a
    #: latency is taken to be shorter than that break. Like the fill timings it
    #: governs simulated orders: an execution plan's children are worked at the
    #: events their algorithm schedules.
    POST_LATENCY_EVENT = "post_latency_event"


@dataclass(frozen=True, slots=True)
class RestRemainder:
    """What a partial fill leaves keeps working, for a stated while (v4.3, ADR-0060).

    Declared on ``ExecutionPipelineConfig.remainder``; without it a partial
    fill's remainder is cancelled in the step that partially filled it, as every
    run before ADR-0060 did (ADR-0014 decision 3). With it, the remainder of an
    order that would otherwise be cancelled keeps working: a turn at each of its
    asset's following events, of the order's own kind -- a market remainder
    makes a market attempt at each -- and a turn that fills nothing counts
    against its rest. When the rest ends the remainder is cancelled, and what it
    holds is freed. An immediate-or-cancel or fill-or-kill order is withdrawn
    after its first turn whatever the policy, and a limit order's remainder
    already rests at its limit.

    Attributes:
        events: How many of its asset's following events the remainder works
            for, a positive integer; or ``None`` when ``seconds`` is stated.
        seconds: How long after the partial fill the remainder works, in
            seconds, positive and finite; or ``None`` when ``events`` is stated.
            A turn at or after that instant is not taken.

    Raises:
        ExecutionValidationError: Unless exactly one of the two is stated, and
            stated as above.
    """

    events: int | None = None
    seconds: float | None = None

    def __post_init__(self) -> None:
        if (self.events is None) == (self.seconds is None):
            raise ExecutionValidationError(
                "A resting remainder states how long it rests: events or seconds, exactly one."
            )
        if self.events is not None and (
            isinstance(self.events, bool) or not isinstance(self.events, int) or self.events < 1
        ):
            raise ExecutionValidationError(
                f"A remainder rests for a positive whole number of events, got {self.events!r}."
            )
        if self.seconds is not None and (
            isinstance(self.seconds, bool)
            or not isinstance(self.seconds, int | float)
            or not math.isfinite(self.seconds)
            or self.seconds <= 0
        ):
            raise ExecutionValidationError(
                f"A remainder rests for a positive, finite number of seconds, got {self.seconds!r}."
            )


@slot_init
@dataclass(frozen=True, slots=True)
class LiquidityContext:
    """What one order is asking of the venue at one market event.

    Attributes:
        asset_id: Asset being traded.
        side: Direction of the order.
        requested_quantity: Quantity still to fill.
        price: Reference market price for the event.
        available_quantity: Quantity the venue is showing, or ``None`` when the
            event carries no size information (a quote with no size, say).
        timestamp: Event timestamp.
        taken: What of ``available_quantity`` this run's other orders have taken
            already, for a policy that caps the run (v4.5; see :class:`FillPolicy`).
            Zero for any other.
    """

    asset_id: str
    side: Side
    requested_quantity: Decimal
    price: Decimal
    available_quantity: Decimal | None
    timestamp: float
    taken: Decimal = Decimal("0")


@slot_init
@dataclass(frozen=True, slots=True)
class DisplayedLevel:
    """One price a book displays, as an order that would take it finds it (v4.4, ADR-0086).

    Attributes:
        price: The displayed price.
        size: The size the book displays there.
        taken: What of that size this run has taken already. The replayed book
            never met the run's orders, so it goes on displaying it.
    """

    price: Decimal
    size: Decimal
    taken: Decimal = Decimal("0")

    @property
    def left(self) -> Decimal:
        """What is displayed there that this run has not taken."""

        return ACCOUNTING_CONTEXT.subtract(self.size, self.taken)


@slot_init
@dataclass(frozen=True, slots=True)
class LevelFill:
    """What an order takes at one displayed price: one execution of its own (v4.4, ADR-0086)."""

    price: Decimal
    quantity: Decimal


@slot_init
@dataclass(frozen=True, slots=True)
class FillDecision:
    """The venue's answer: what to fill, and how much of it.

    ``quantity`` of ``None`` means "whatever remains on the order", which is the
    only sensible reading for a non-trading status.

    ``fills`` is what the order takes at each displayed price, best first, when
    a policy walked the book (:meth:`BookFillPolicy.walk`); ``quantity`` is then
    their total. Empty for a fill at one price.
    """

    status: FillStatus
    quantity: Decimal | None = None
    fills: tuple[LevelFill, ...] = ()


class FillPolicy(Protocol):
    """Decides the execution outcome for one order at one market event.

    A policy that caps the participant, and not each of its orders, sets
    ``shares_an_event = True`` on its class. Its run then keeps what the orders took of
    what each instrument last showed, and :attr:`LiquidityContext.taken` says it (v4.5).
    """

    def decide(self, context: LiquidityContext) -> FillDecision: ...


class BookFillPolicy(FillPolicy, Protocol):
    """A fill policy that may fill one order at several displayed prices (v4.4, ADR-0086).

    Optional: a run whose policy defines :meth:`walk` *walks the book*, and one
    whose policy does not is asked :meth:`FillPolicy.decide` for every order, so
    every policy written against :class:`FillPolicy` keeps working. In a run that
    walks, ``decide`` still answers for what trades at one price: an auction, a
    bar's open, a stop reached inside a bar, and a resting order whose limit a
    print or a bar reached.
    """

    def walk(
        self,
        context: LiquidityContext,
        levels: tuple[DisplayedLevel, ...] | None,
        *,
        whole_units: bool,
    ) -> FillDecision:
        """What the order takes of ``levels``, and at which of them.

        ``levels`` are the prices the order may take, best first: those the book
        displays on the side it crosses, within its limit and the venue's band,
        that this run has not taken whole. Empty when there is none. ``None``
        when the asset has never shown a book or a quote, so nothing says at which
        prices the order would trade: the answer is then a fill at
        ``context.price``, as ``decide``'s is, or a refusal. An order whose book
        no longer stands is not asked about: it waits for the next one displayed.

        Given levels, an answer that fills names in :attr:`FillDecision.fills` the
        displayed prices it takes, best first and each once, none for more than
        is left there or in all than the order asks for -- and, where the run
        trades ``whole_units``, in whole units but for what completes the order.
        The pipeline refuses any other.

        Asked for an order that takes liquidity, which trades at the prices named,
        an execution at each; and for a resting order the displayed prices
        crossed, which trades once at its own limit for what reached it there.
        """
        ...


@dataclass(frozen=True, slots=True)
class ImmediateFill:
    """Fill the whole requested quantity at the event price.

    The default, and the semantics every pre-v2.2 caller got by passing
    ``FillStatus.FULL_FILL``: liquidity is assumed unlimited.
    """

    def decide(self, context: LiquidityContext) -> FillDecision:
        return FillDecision(FillStatus.FULL_FILL, context.requested_quantity)


@dataclass(frozen=True, slots=True)
class StaticFill:
    """Always return the same outcome, whatever the market shows.

    Expresses the fixed ``fill_status`` / ``fill_quantity`` arguments as a
    policy, so a configuration can select a rejecting, expiring or unfilled
    venue without a separate code path.
    """

    status: FillStatus = FillStatus.FULL_FILL
    quantity: Decimal | None = None

    def decide(self, context: LiquidityContext) -> FillDecision:
        quantity = self.quantity if self.quantity is not None else context.requested_quantity
        return FillDecision(self.status, quantity)


@dataclass(frozen=True, slots=True)
class LiquidityCappedFill:
    """Fill an order only up to a share of the liquidity the event showed.

    ``participation_rate`` is the fraction of ``available_quantity`` one *order*
    may take: two that meet one event each take it. (Until v4.5 this said that the
    participant might, which it never held to: V45-F10. :class:`SharedLiquidityCap`
    does.) An order larger than that share fills partially; an
    event showing no liquidity produces no fill at all. When the event carries
    no size information the policy has nothing to cap against and fills in
    full, which keeps it usable on quote feeds without sizes.
    """

    participation_rate: Decimal = Decimal("1")

    def decide(self, context: LiquidityContext) -> FillDecision:
        available = context.available_quantity
        if available is None:
            return FillDecision(FillStatus.FULL_FILL, context.requested_quantity)

        return _within(available * self.participation_rate, context)


def _within(cap: Decimal, context: LiquidityContext) -> FillDecision:
    """What an order gets where at most ``cap`` is left for it."""

    if cap <= Decimal("0"):
        return FillDecision(FillStatus.NO_FILL, None)
    if cap >= context.requested_quantity:
        return FillDecision(FillStatus.FULL_FILL, context.requested_quantity)
    return FillDecision(FillStatus.PARTIAL_FILL, cap)


@dataclass(frozen=True, slots=True)
class StrictLiquidityCappedFill:
    """Fill only up to a share of the liquidity the event showed, and refuse an event without it.

    :class:`LiquidityCappedFill`'s cap, in its strict mode (v4.3, ADR-0060):
    given an event that carries no size, it has nothing to cap against, and it
    refuses rather than fill in full -- a run that declared a cap is told its
    data cannot apply one. A new class rather than a field on
    :class:`LiquidityCappedFill`, whose description, and so every capped run's
    identity, a new field would move. It is each order's cap, as there.

    Attributes:
        participation_rate: The share of ``available_quantity`` one order may
            take, a ``Decimal`` in ``(0, 1]``.

    Raises:
        ExecutionValidationError: When made with another rate; and from
            :meth:`decide`, given an event with no size.
    """

    participation_rate: Decimal = Decimal("1")

    def __post_init__(self) -> None:
        _require_rate(self.participation_rate)

    def decide(self, context: LiquidityContext) -> FillDecision:
        available = context.available_quantity
        if available is None:
            raise ExecutionValidationError(
                f"The event for {context.asset_id} at {context.timestamp!r} shows no size, and the "
                "run declared a strict liquidity cap: it cannot be applied to data without sizes."
            )
        return _within(available * self.participation_rate, context)


@dataclass(frozen=True, slots=True)
class SharedLiquidityCap:
    """Fill only up to a share of what an event showed, for all the run's orders together (v4.5).

    What a participant that takes a tenth of the volume does, however many orders it has: a
    remainder still working and the next day's order have one tenth of the bar between them,
    first come first served, and so do orders routed to two venues, since the event shows one
    size. The share is of what the event showed on the side an order takes: a quote shows two,
    and a bar's volume or a print's size is one for purchases and sales alike.

    An order that finds the share used is unfilled, as at an event that shows nothing; but
    where the run rests a remainder
    (:class:`RestRemainder`) all of it is one, and works on.

    It is a policy of its own, and :class:`LiquidityCappedFill` stays each order's cap, so that a
    run recorded or saved under that one goes on as it began (V45-F10).

    Attributes:
        participation_rate: The share of ``available_quantity`` the run may
            take, a ``Decimal`` in ``(0, 1]``.
        sizes_required: Whether an event that shows no size is refused. ``False`` fills an
            order in full at one: there is nothing to cap against.

    Raises:
        ExecutionValidationError: When made with another rate, or without saying what an
            event with no size does; and from :meth:`decide`, given one that is refused.
    """

    shares_an_event: ClassVar[bool] = True

    participation_rate: Decimal
    sizes_required: bool

    def __post_init__(self) -> None:
        _require_rate(self.participation_rate)
        if not isinstance(self.sizes_required, bool):
            raise ExecutionValidationError(
                f"sizes_required is True or False, got {self.sizes_required!r}: a cap says what "
                "an event with no size to cap against does."
            )

    def decide(self, context: LiquidityContext) -> FillDecision:
        available = context.available_quantity
        if available is None:
            if self.sizes_required:
                raise ExecutionValidationError(
                    f"The event for {context.asset_id} at {context.timestamp!r} shows no size, and "
                    "the run's liquidity cap requires one: it cannot be applied to data without."
                )
            return FillDecision(FillStatus.FULL_FILL, context.requested_quantity)
        cap = ACCOUNTING_CONTEXT.multiply(available, self.participation_rate)
        return _within(ACCOUNTING_CONTEXT.subtract(cap, context.taken), context)


@dataclass(frozen=True, slots=True)
class BookWalkFill:
    """Take what the book displays, price by price, until the order is filled (v4.4, ADR-0086).

    An order larger than the best displayed size does not stop there: it takes
    the next price, and the next. Each price it takes is an execution of its
    own, at that price, best first and at one instant -- so an order's average
    price is what its size cost against the book it met, with no model of impact
    between. What the book does not display is not filled, and what remains
    follows the order's terms and the run's remainder policy.

    A limit order takes only the prices within its limit, and rests with what is
    left. A quote is a book of one price a side.

    A displayed book stands until the asset trades at its best prices or beyond
    them, a bar closes beyond them, or it splits. While it stands an order takes
    from it at any event, a print's or a bar's included; after that, what is left
    of it is not known, and an order that would take waits for the next book or
    quote the asset displays. Each displayed size is taken once: what the run took
    of a price stays taken while the feed goes on displaying it.

    An asset that has never shown a book or a quote displays no price to take.
    ``otherwise`` is the policy its orders are filled by, at the event's one
    price; without it such an order is refused with the reason, since a run that
    declared a walk would otherwise not be told that its data shows no book.

    Attributes:
        participation_rate: The share of the size displayed at each price that
            this run may take, a ``Decimal`` in ``(0, 1]``. It bounds every
            order of the run together at a price, not each of them apart; and a
            resting order's fill, as a share of what reached it.
        otherwise: What fills an order in an asset that has never shown a book or
            a quote, or ``None`` to refuse it.

    Raises:
        ExecutionValidationError: When made with another rate; from :meth:`walk`,
            given no levels and no ``otherwise``; and from :meth:`decide`, given
            an event with no size.
    """

    participation_rate: Decimal = Decimal("1")
    otherwise: FillPolicy | None = None

    def __post_init__(self) -> None:
        _require_rate(self.participation_rate)

    def walk(
        self,
        context: LiquidityContext,
        levels: tuple[DisplayedLevel, ...] | None,
        *,
        whole_units: bool,
    ) -> FillDecision:
        """What the order takes at each of ``levels``: this run's share, best price first.

        Where the run trades ``whole_units``, the whole units of that share.
        """

        if levels is None:
            if self.otherwise is not None:
                return self.otherwise.decide(context)
            raise ExecutionValidationError(
                f"The run walks the book, and {context.asset_id} has shown none by "
                f"{context.timestamp!r}, nor a quote: nothing says at which prices an order for "
                f"{context.requested_quantity} would trade. Give the run its depth, or name on "
                "BookWalkFill.otherwise the policy that fills an order without a book."
            )
        ctx = ACCOUNTING_CONTEXT
        wanted = context.requested_quantity
        fills: list[LevelFill] = []
        for level in levels:
            allowed = ctx.subtract(ctx.multiply(level.size, self.participation_rate), level.taken)
            if whole_units:
                allowed = allowed.to_integral_value(rounding=ROUND_DOWN)
            quantity = min(allowed, wanted)
            if quantity <= _ZERO:
                continue
            fills.append(LevelFill(level.price, quantity))
            wanted = ctx.subtract(wanted, quantity)
            if wanted <= _ZERO:
                break
        if not fills:
            return FillDecision(FillStatus.NO_FILL, None)
        filled = ctx.subtract(context.requested_quantity, wanted)
        status = FillStatus.FULL_FILL if wanted <= _ZERO else FillStatus.PARTIAL_FILL
        return FillDecision(status, filled, tuple(fills))

    def decide(self, context: LiquidityContext) -> FillDecision:
        """A fill at one price: this run's share of what the event showed there.

        :class:`StrictLiquidityCappedFill`'s answer: an order's share of an
        auction, of the bar it opens with, or of what reached its limit.
        """

        return StrictLiquidityCappedFill(self.participation_rate).decide(context)


def _require_rate(rate: Decimal) -> None:
    if not isinstance(rate, Decimal) or not rate.is_finite() or not 0 < rate <= 1:
        raise ExecutionValidationError(
            f"A participation rate is a Decimal in (0, 1], got {rate!r}."
        )
