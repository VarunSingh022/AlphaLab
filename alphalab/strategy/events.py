"""Events and Intent models crossing the Strategy boundary.

:data:`StrategyInboundEvent` is what :class:`~alphalab.strategy.dispatcher.Dispatcher`
accepts, and it is the narrowest type this package can honestly write.

Two families reach a strategy hook. The three declared here --
:class:`FillEvent`, :class:`OrderEvent`, :class:`TimerEvent` -- and the canonical
market vocabulary in ``alphalab.market.events``, which **cannot be named from
this package**: ADR-0016 decision 3 is normative that ``alphalab.strategy``
acquires no dependency on ``alphalab.market``, and
``tests/regression/test_instrument_identity_reaches_a_fill.py`` enforces it.

Both families derive from :class:`~alphalab.common.events.BaseEvent`, and
``alphalab.common`` is below both, so that is the supertype the union has in
common and the one this alias names. Until v2.17 the parameter was ``Any``,
which is what ADR-0032 category C finding 4 recorded; ``BaseEvent`` is a real
narrowing rather than a cosmetic one -- a bare ``object()``, a dict, a string or
an intent is now a static error at the call site instead of an event that
silently reaches no hook.

**It is deliberately not narrower, and the reason is the interesting part.**
What separates ``alphalab.market.events.TickReceived`` from another
``TickReceived`` (``alphalab.live.events`` had one until v3.10; a host
application may define its own) is the module it is defined in, and no
static type can express that -- which is exactly why
:func:`~alphalab.strategy.dispatcher.market_hook_for` discriminates on
``(module, name)`` at runtime. A ``Protocol`` here would admit the impostor, so
it would read as a stronger guarantee while being a weaker one. The precise
check stays where it can be precise, and the static type says what is true.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from decimal import Decimal
from enum import StrEnum
from typing import Any

from alphalab.common.events import BaseEvent
from alphalab.common.evolve import slot_init
from alphalab.common.order_terms import MARKET, OrderTerms
from alphalab.common.point_in_time import AvailabilityBasis, PointInTimeStamp, StampedRecord

__all__ = [
    "CancelRefused",
    "CapitalRefused",
    "ChildFillReceived",
    "ConversionRefused",
    "ExerciseRefused",
    "FillEvent",
    "Intent",
    "IntentKind",
    "Leg",
    "LifecycleTransitioned",
    "ObservationReceived",
    "OrderEvent",
    "PackageRefused",
    "Publication",
    "PublishRefused",
    "SliceClosed",
    "StrategyInboundEvent",
    "StrategyRuntimeEvent",
    "TimerEvent",
]

#: What the dispatcher accepts. See the module docstring for why it is this and
#: not the exact union of routed classes.
type StrategyInboundEvent = BaseEvent


class IntentKind(StrEnum):
    """What an :class:`Intent`'s ``target`` states.

    Made explicit in v3.10 so the meaning is carried by the data rather than by
    a docstring: until then :class:`Intent` described itself as a "target
    position/weight" while allocation treated ``target`` as an order delta, so a
    strategy that followed the docstring accumulated positions (ledger ALC-002).
    The two target kinds are v3.11's (ledger FEA-001); a v3.10 intent goes on
    meaning what it meant.

    A **target** is measured against the strategy's *own* position -- its share
    of every fill of an order it contributed to, which allocation keeps -- plus
    its share of what is still working, never the account's: two strategies
    trading one instrument each reach their own target. The difference is
    rounded toward zero onto the instrument's lot grid, and an order below the
    instrument's minimum notional is refused rather than scaled up. Emitting the
    same target twice asks for nothing the second time.
    """

    #: A signed order delta: how much to buy (positive) or sell (negative) now,
    #: in the units the configured sizing model reads -- a quantity for
    #: ``FixedQuantitySizing``, a notional for ``FixedDollarSizing``, a fraction
    #: of the strategy's capital for ``TargetWeightSizing``. It does not depend
    #: on the current position: emitting it twice asks for it twice.
    DELTA = "delta"
    #: The signed position the strategy wants to hold, in the asset's units,
    #: scaled by ``strength``. Not read by the sizing model: it is a quantity.
    TARGET_QUANTITY = "target_quantity"
    #: The signed fraction of the strategy's capital it wants to hold in the
    #: asset, scaled by ``strength`` -- the capital ``TargetWeightSizing`` reads,
    #: valued at the asset's price in the budget's currency.
    TARGET_WEIGHT = "target_weight"
    #: An instruction to exercise ``target`` whole contracts of the strategy's
    #: own long position in the option ``instrument`` (v4.2.0, ledger FUT-014).
    #: Not an order: allocation, risk and the OMS never see it. It takes effect
    #: at the instant of the event whose hook returned it, at the end of that
    #: event's step, through the checks a scheduled
    #: :class:`~alphalab.portfolio.corporate_actions.Exercise` passes -- the
    #: contract's window, the strategy's own contracts, no working orders, the
    #: delivery the book can take -- and a cash-settled contract settles
    #: against the last price the run observed for its underlying, never a value
    #: the strategy supplies. In a live session whoever holds the account makes
    #: it, so it is refused and says so (v4.5, ADR-0139). Refused, it is recorded as an
    #: :class:`ExerciseRefused` and nothing moves. ``strength`` must be one and
    #: ``terms`` the default.
    EXERCISE = "exercise"
    #: An instruction to withdraw every order the strategy alone has working in
    #: ``instrument`` (v4.2.0): a resting limit or stop it no longer wants. Not
    #: an order: it takes effect at once, at the instant of the event whose hook
    #: returned it -- after that event's fills, before the batch's orders are
    #: placed, so a cancel and a new limit in one return replace a quote. An
    #: order netted with another strategy's is not withdrawn, nor is one worked
    #: by an execution plan or held at a venue; each is recorded as a
    #: :class:`CancelRefused`. With nothing working it asks for nothing.
    #: ``target`` must be zero, ``strength`` one and ``terms`` the default.
    #: ``metadata["order"]`` names one order, by the id ``on_order`` and
    #: ``context.orders`` give it, and the rest work on (v4.4, ADR-0099); one that is
    #: not working is recorded as a :class:`CancelRefused`. With a package's label for
    #: ``instrument`` it withdraws the packages working under it, every leg, and
    #: ``metadata["order"]`` names one of them by its ``package_id`` (v4.5, ADR-0138).
    CANCEL = "cancel"
    #: A holder's election in a corporate action offering alternatives
    #: (phase 3, ledger FUT-024): ``target`` is the alternative's index, and
    #: ``metadata["action"]`` the action's reference. Not an order: recorded,
    #: as an :class:`ElectionMade`, and read when the action takes effect --
    #: counted only between its announcement and its deadline. ``strength`` must
    #: be one and ``terms`` the default.
    ELECT = "elect"
    #: An instruction to amend the one order the strategy alone has working in
    #: ``instrument`` (phase 3, ledger FUT-029): ``target`` is the quantity it
    #: should have left working, and ``terms`` its terms, of the order's own
    #: type and time in force. A reduction at the same prices is made in place
    #: and keeps the order's queue priority; any other amend withdraws it and
    #: places its replacement through allocation, risk and the OMS, at the back
    #: of its queue. One the run cannot make is recorded as an
    #: :class:`AmendRefused`. ``strength`` must be one. Of several orders it is the
    #: one ``metadata["order"]`` names by its id, or else the one of the terms' own
    #: type, time in force and set of alternatives (v4.4, ADR-0099).
    AMEND = "amend"
    #: A package (v4.3, ADR-0062): several instruments traded together, all or
    #: none at one instant. :attr:`Intent.legs` names them, each with its signed
    #: ratio, and ``target`` is the signed number of packages to trade now, so a
    #: leg's quantity is ``target * strength * ratio``. ``instrument`` is the
    #: package's label, the strategy's own, recorded and never resolved.
    #: Packages with the same legs and terms net across strategies, never with
    #: an order for one instrument. Risk approves the package whole, its legs
    #: are worked only together, and it fills at the close of an instant that
    #: priced every leg, every leg in full or none. A market package is the
    #: first form: one of other terms, of fewer than two legs, naming a leg
    #: twice or with a ratio of zero is refused whole, and recorded.
    PACKAGE = "package"
    #: What one member of the run has as its capital from now on (v4.4, ADR-0096):
    #: ``instrument`` is the member's ``strategy_id`` and ``target`` the amount, in
    #: the budget's currency. Not an order: only the strategy the budget names as
    #: its allocator (:attr:`CapitalBudget.allocator
    #: <alphalab.allocation.budget.CapitalBudget.allocator>`) may ask it, of a
    #: strategy the budget states an amount for. The allocator is asked before
    #: every other strategy an event reaches, and what it sets is in force before
    #: they are, so each reads and is sized against the same amount. Nothing a
    #: member holds or has working moves. One the run cannot set is recorded as a
    #: :class:`CapitalRefused`. ``target`` is not negative, ``strength`` one and
    #: ``terms`` the default.
    CAPITAL = "capital"
    #: The holder's own right to turn a holding into what it stands for (v4.5, ADR-0111): a
    #: convertible bond into its shares, a receipt into the share, a fund's units into their
    #: basket, by the terms the record states (``InstrumentRecord.conversion``).
    #: ``instrument`` is what is converted and ``target`` how many of the strategy's own units;
    #: below zero, how many are to be made of its components, where the terms go both ways. Not
    #: an order: carried out as :attr:`EXERCISE` is, at the end of the step that asked for it,
    #: at once and whole, or refused and recorded as a :class:`ConversionRefused`.
    #: ``strength`` is one and ``terms`` the default.
    CONVERT = "convert"
    #: Something for the other strategies of the run to know (v4.5, ADR-0109): a regime, a
    #: forecast, a budget. ``instrument`` is the topic, ``target`` a number and ``metadata``
    #: whatever else, as text. Not an order: once the step that made it is done, each other
    #: strategy subscribed to ``observations`` of the topic receives it in ``on_observation``,
    #: as an :class:`ObservationReceived` whose record is a :class:`Publication`, in the order
    #: it was published and at the same instant. ``strength`` is one and ``terms`` the default.
    PUBLISH = "publish"
    #: A timer of the strategy's own (v4.5, ADR-0109): ``instrument`` is its name and
    #: ``target`` the seconds from now, which may be a fraction. At that instant ``on_timer``
    #: receives a :class:`TimerEvent` of the name, whatever the strategy subscribes to, once,
    #: after everything else of the instant. Another of the same name replaces it, and one of
    #: zero seconds withdraws it. It is kept with the run and fires after a restart. Not an
    #: order: ``strength`` is one and ``terms`` the default.
    WAKE = "wake"


@dataclass(frozen=True, slots=True)
class Leg:
    """One instrument of a package intent, and its signed ratio (v4.3, ADR-0062).

    Attributes:
        instrument: The leg's ``asset_id``.
        ratio: Its signed quantity per package -- a sale's negative.
    """

    instrument: str
    ratio: Decimal


@slot_init
@dataclass(frozen=True, slots=True)
class Intent:
    """What a strategy asks for: an order delta, or a position to hold.

    This is the sole mechanism for a strategy to affect the outside world.
    What ``target`` states is ``kind``'s: by default (:attr:`IntentKind.DELTA`)
    it is how much to trade now, read by the run's sizing model; since v3.11 it
    may instead be the position the strategy wants to hold, as a quantity or as
    a weight of its capital, and allocation computes the order that gets there
    (see :class:`IntentKind`). Allocation nets what every strategy asks for per
    instrument and terms into one order.

    Attributes:
        strategy_id: The strategy asking.
        instrument: The asset it is for.
        target: What ``kind`` says: a signed delta in the sizing model's units,
            or the signed position to hold, as a quantity or as a weight of
            the strategy's capital.
        strength: A scale in ``[0, 1]`` applied to ``target`` -- by the sizing
            model for a delta, by allocation for a target.
        terms: How the order is to be executed -- market, limit, stop, and how
            long it lives. A market order good for the day unless stated. Since
            v3.11; it replaced ``execution_directive``, a mapping nothing ever
            read (ledger EXE-003). Allocation nets only intents whose terms are
            equal: a limit and a market order for one asset are two orders.
        kind: What ``target`` states: a delta (the default), a target
            quantity or a target weight. See :class:`IntentKind`.
        legs: A ``PACKAGE`` intent's legs, in the order given (v4.3,
            ADR-0062); empty for every other kind.
        correlation_id: A name for the strategy's own records. Nothing reads it, and it is not
            given back: :attr:`tag` is.
        tag: What the strategy calls the request (v4.5, ADR-0125). Every piece of news of it
            says it back, in ``tags``, and so does ``context.orders``: two orders in one
            instrument are told apart by it. Requests netted into one order keep each its own.
    """

    strategy_id: str
    instrument: str
    target: Decimal
    strength: Decimal = Decimal("1.0")
    horizon: str = "default"
    terms: OrderTerms = MARKET
    correlation_id: str = ""
    timestamp: float = 0.0
    metadata: Mapping[str, str] = field(default_factory=dict)
    kind: IntentKind = IntentKind.DELTA
    legs: tuple[Leg, ...] = ()
    tag: str = ""


def _told[Event: BaseEvent](event: Event, *stated: str) -> dict[str, Any]:
    """An event's fields, those ``stated`` only where they say something: each came after v4.4."""

    return {
        each.name: value
        for each in fields(event)
        if (value := getattr(event, each.name)) or each.name not in stated
    }


@dataclass(frozen=True, slots=True)
class StrategyRuntimeEvent(BaseEvent):
    """Base class for all Strategy Runtime system events."""

    pass


@dataclass(frozen=True, slots=True)
class LifecycleTransitioned(StrategyRuntimeEvent):
    """Emitted when a strategy moves between lifecycle states."""

    strategy_id: str
    old_state: str
    new_state: str
    reason: str = ""


@dataclass(frozen=True, slots=True)
class ExerciseRefused(StrategyRuntimeEvent):
    """A strategy's exercise instruction the run could not carry out (v4.2.0, ledger FUT-014).

    Recorded in the strategy runtime's event log, so a run says what it declined
    and why; nothing moved. The strategy keeps running: a refused exercise --
    outside the contract's window, beyond the strategy's own contracts, a
    delivery the book cannot take -- is a decision the venue turned down, not a
    malformed intent.

    Attributes:
        strategy_id: The strategy that asked.
        asset_id: The option it asked to exercise.
        contracts: How many it asked to exercise.
        reason: Why the run refused, in a sentence.
    """

    strategy_id: str
    asset_id: str
    contracts: Decimal
    reason: str


@dataclass(frozen=True, slots=True)
class AmendRefused(StrategyRuntimeEvent):
    """A strategy's amend the run could not make (phase 3, ledger FUT-029).

    Attributes:
        strategy_id: The strategy that asked.
        asset_id: The instrument it asked to amend an order in.
        reason: Why, in a sentence: no order or several of its own, one netted
            or held at a venue, or terms the order cannot take.
    """

    strategy_id: str
    asset_id: str
    reason: str


@dataclass(frozen=True, slots=True)
class ElectionMade(StrategyRuntimeEvent):
    """A strategy's election in a corporate action, as it made it (phase 3, ledger FUT-024).

    Recorded in the strategy runtime's event log at the instant the strategy
    returned it. The action reads the latest one each holder made between its
    announcement and its deadline when it takes effect; one outside them, or
    naming no alternative the action offers, is kept as made and not counted.

    Attributes:
        strategy_id: The strategy electing.
        asset_id: The holding the action is on.
        action: The action's reference.
        alternative: The index of the alternative elected.
    """

    strategy_id: str
    asset_id: str
    action: str
    alternative: int


@dataclass(frozen=True, slots=True)
class UnitsElected(StrategyRuntimeEvent):
    """A strategy's election of some of its holding, as it made it (phase 4, ledger FUT-030).

    An election naming ``metadata['units']``: that many units of the holding
    elect the alternative, the rest as the strategy elects them otherwise, or
    the action's default. Counted, as an :class:`ElectionMade` is, between the
    action's announcement and its deadline; a later one for the same
    alternative replaces it, and a whole-holding election replaces them all.

    Attributes:
        strategy_id: The strategy electing.
        asset_id: The holding the action is on.
        action: The action's reference.
        alternative: The index of the alternative elected.
        units: How many units of the holding elect it, above zero.
    """

    strategy_id: str
    asset_id: str
    action: str
    alternative: int
    units: Decimal


@dataclass(frozen=True, slots=True)
class HoldersRecorded(StrategyRuntimeEvent):
    """Each strategy's holding at a corporate action's record instant (phase 4, ledger FUT-030).

    What the run recorded, at the record instant the action declares, of who
    held it and how much: what each holder may elect for, however its holding
    moves after. A strategy holding none then elects for none.

    Attributes:
        asset_id: The holding the action is on.
        action: The action's reference.
        holders: Strategy id to its signed holding at the record instant.
    """

    asset_id: str
    action: str
    holders: Mapping[str, Decimal]


@dataclass(frozen=True, slots=True)
class TermsAnnounced(StrategyRuntimeEvent):
    """A corrected version of an elective action's terms, recorded at its announcement (FUT-038).

    The run's record of when each version became known: the original is the
    action's own announcement, and each correction a version of its own, never
    a rewrite of the one before.

    Attributes:
        asset_id: The holding the action is on.
        action: The action's reference.
        version: The version announced: the first correction is 1.
    """

    asset_id: str
    action: str
    version: int


@dataclass(frozen=True, slots=True)
class CancelRefused(StrategyRuntimeEvent):
    """A working order a strategy's cancel instruction could not withdraw (v4.2.0).

    Recorded in the strategy runtime's event log; the order works on. The
    strategy keeps running: an order netted with another strategy's, worked by
    an execution plan, or held at a venue is not the strategy's alone to
    withdraw.

    Attributes:
        strategy_id: The strategy that asked.
        asset_id: The instrument it asked to cancel in.
        order_id: The order left working, or the one asked for by name that is not
            (v4.4).
        reason: Why, in a sentence.
    """

    strategy_id: str
    asset_id: str
    order_id: str
    reason: str


@dataclass(frozen=True, slots=True)
class PackageRefused(StrategyRuntimeEvent):
    """A package intent the run refused whole (v4.3, ADR-0062).

    Recorded in the strategy runtime's event log; no leg was placed, and nothing
    allocation reserved for it is held. The strategy keeps running.

    Attributes:
        strategy_id: The strategy that asked.
        label: The package's label, its intent's ``instrument``.
        reason: Why, in a sentence.
    """

    strategy_id: str
    label: str
    reason: str


@dataclass(frozen=True, slots=True)
class ConversionRefused(StrategyRuntimeEvent):
    """A holder's conversion the run could not carry out (v4.5, ADR-0111).

    Recorded in the strategy runtime's event log; nothing moved, and the strategy keeps running.

    Attributes:
        strategy_id: The strategy that asked.
        asset_id: What it asked to convert.
        units: How many units; below zero, how many it asked to have made.
        reason: Why not, in a sentence.
    """

    strategy_id: str
    asset_id: str
    units: Decimal
    reason: str


@dataclass(frozen=True, slots=True)
class PublishRefused(StrategyRuntimeEvent):
    """A publication the run told nobody (v4.5, ADR-0109).

    Recorded in the strategy runtime's event log: strategies that answer each other's
    publications with more of their own would never let a step end.

    Attributes:
        strategy_id: The strategy that published it.
        topic: What it was about.
        reason: Why it was not told, in a sentence.
    """

    strategy_id: str
    topic: str
    reason: str


@dataclass(frozen=True, slots=True)
class Publication:
    """What one strategy of a run told the others (v4.5, ADR-0109).

    The record of the :class:`ObservationReceived` a subscribed strategy hears it by.

    Attributes:
        strategy_id: Who said it.
        topic: What it is about, by whatever name the strategies share.
        value: The number it states.
        details: Whatever else it states, as text.
        published_at: When it was said, and known.
    """

    strategy_id: str
    topic: str
    value: Decimal
    details: Mapping[str, str]
    published_at: float

    @property
    def stamp(self) -> PointInTimeStamp:
        """Known from the instant it was said."""

        return PointInTimeStamp(self.published_at, self.published_at, AvailabilityBasis.DECLARED)

    @property
    def record_id(self) -> str:
        """Who said it, of what and when."""

        return f"{self.strategy_id}:{self.topic}:{self.published_at!r}"


@dataclass(frozen=True, slots=True)
class CapitalRefused(StrategyRuntimeEvent):
    """A capital instruction the run did not carry out (v4.4, ADR-0096).

    Recorded in the strategy runtime's event log; every member's capital is what
    it was, and the strategy keeps running.

    Attributes:
        strategy_id: The strategy that asked.
        member: The strategy whose capital it asked to set.
        capital: The amount it asked for.
        reason: Why not, in a sentence: the budget names another allocator, or
            none, or states no amount for the member.
    """

    strategy_id: str
    member: str
    capital: Decimal
    reason: str


@dataclass(frozen=True, slots=True)
class TimerEvent(StrategyRuntimeEvent):
    """Synthetic event injected by the Scheduler to wake up strategies."""

    timer_id: str
    schedule_type: str


@dataclass(frozen=True, slots=True)
class OrderEvent(StrategyRuntimeEvent):
    """What became of an order the strategy contributed to, as of the end of a step.

    Since v3.11 the execution pipeline delivers one after every step that
    touched an order -- created it, filled it, cancelled or expired it -- and
    one for every request risk refused, to each strategy that contributed to it
    and subscribed to ``orders`` (ledger EXE-005). A step that accepts and fills
    an order delivers one event, carrying ``"filled"``: the status the order
    ended the step in, not every status it passed through.

    Since v4.4 (ADR-0098) it tells of everything else that becomes of what a strategy
    asks for: an order its venue ended or changed, one a split or a settlement
    withdrew, a parent an execution plan is done with, a request allocation declined,
    and an amendment, a cancel or a package that could not be made.

    It does not tell a strategy of its own cancel in a run that fills its own orders, which
    withdraws the order there and then. A venue does so when it can, and is then told of:
    ``context.orders`` says whether an order still works, in both.

    Attributes:
        order_id: The order, or the refused request, by id. A request allocation
            declined, or an instruction that could not be made, goes by the refusal's.
        instrument: Its asset; for a package refused whole, its label.
        status: The order's status -- an ``OrderStatus`` value -- or
            ``"rejected"`` for a request refused before it became an order.
        reason: Why it was refused, or ended, or was left as it was, in the venue's words
            when they are its own. Empty when nothing was said.
        quantity: The order's quantity, when there is an order.
        filled_quantity: How much of it has filled, when there is an order.
        package_id: For a leg of a package, the package it belongs to (v4.3,
            ADR-0062): its legs share it. Empty otherwise.
        breached: For a request risk refused, each limit it would have passed: the rule's
            name, what it came to and what is allowed (v4.5). Empty otherwise.
        tags: What the strategy called each of its requests the order is for, or the one that
            was refused (v4.5, ADR-0125): :attr:`Intent.tag`. Empty where it named none.
    """

    order_id: str
    instrument: str
    status: str
    reason: str = ""
    quantity: Decimal | None = None
    filled_quantity: Decimal | None = None
    package_id: str = ""
    breached: tuple[tuple[str, Decimal, Decimal], ...] = ()
    tags: tuple[str, ...] = ()

    def __serializable__(self) -> dict[str, Any]:
        return _told(self, "breached", "tags")


@dataclass(frozen=True, slots=True)
class FillEvent(StrategyRuntimeEvent):
    """A fill of an order the strategy contributed to.

    Delivered by the execution pipeline after the step the fill happened in, to
    each contributing strategy subscribed to ``fills`` (ledger EXE-005). Until
    v3.11 the dispatcher routed this type and nothing constructed it, so a
    strategy on the canonical path never learned of its own fills.

    What it took from another strategy of its account, or gave up to one, is told the same
    way (v4.5, ADR-0133): both had asked for opposite sides, so no order was needed.

    Attributes:
        order_id: The order that filled; for what changed hands between strategies, the
            exchange itself.
        instrument: Its asset.
        fill_quantity: What filled, unsigned -- the whole order's fill.
        fill_price: At what price.
        side: The order's side, ``"buy"`` or ``"sell"``.
        attributed_quantity: This strategy's signed share of the fill: the fill
            divided among the strategies a netted order represents by their
            signed contributions, exactly as realized P&L is. For an order one
            strategy asked for alone, the signed fill itself.
        execution_id: The fill's identity. A fill is delivered once.
        package_id: For a leg of a package, the package it belongs to (v4.3,
            ADR-0062). Empty otherwise.
        tags: What the strategy called each of its requests the order is for (v4.5,
            ADR-0125). Empty where it named none.
    """

    order_id: str
    instrument: str
    fill_quantity: Decimal
    fill_price: Decimal
    side: str = ""
    attributed_quantity: Decimal | None = None
    execution_id: str = ""
    package_id: str = ""
    tags: tuple[str, ...] = ()

    def __serializable__(self) -> dict[str, Any]:
        return _told(self, "tags")


@dataclass(frozen=True, slots=True)
class ChildFillReceived(StrategyRuntimeEvent):
    """A fill of one of the children an execution plan works a strategy's order in (v4.3).

    Delivered at the event the child filled at, after the plan's work there, to
    each strategy that contributed to the parent, is subscribed to
    ``child_fills`` and defines ``on_child_fill`` (ADR-0061). What it asks for
    rests until its asset's next event, as what a strategy asks for from a fill
    does. The parent is the order the strategy's intent became; a plan works it
    in children, so until v4.3 the strategy learned of their fills only through
    its book.

    Attributes:
        child_id: The child that filled.
        parent_order_id: The order it works: the one the strategy contributed to.
        instrument: Its asset.
        fill_quantity: What the child filled, unsigned -- the whole fill.
        fill_price: At what price.
        side: The parent's side, ``"buy"`` or ``"sell"``.
        attributed_quantity: This strategy's signed share of the fill, divided
            among the strategies the parent represents by their signed
            contributions, as a :class:`FillEvent`'s is.
        execution_id: The fill's identity, as the parent's execution report
            records it. A fill is delivered once.
        tags: What the strategy called each of its requests the parent is for (v4.5,
            ADR-0125). Empty where it named none.
    """

    child_id: str
    parent_order_id: str
    instrument: str
    fill_quantity: Decimal
    fill_price: Decimal
    side: str = ""
    attributed_quantity: Decimal | None = None
    execution_id: str = ""
    tags: tuple[str, ...] = ()

    def __serializable__(self) -> dict[str, Any]:
        return _told(self, "tags")


@dataclass(frozen=True, slots=True)
class SliceClosed(StrategyRuntimeEvent):
    """Every record sharing one instant has been published (ledger EXE-004).

    A strategy trading across instruments is dispatched once per record, so at
    any single record it sees a market that is part-way through an instant. A
    slice is the instant complete: delivered to strategies subscribed to
    ``slices`` after the last record carrying ``timestamp``, it is the one
    moment a cross-sectional decision sees every price of that instant.

    Attributes:
        assets: The assets a record at this instant was about, sorted.
    """

    assets: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ObservationReceived(StrategyRuntimeEvent):
    """A point-in-time record has become knowable (ledger OFE-009).

    External information -- a statement figure, a news item, an alternative-data
    reading -- delivered on the execution path at its **knowledge instant**:
    ``timestamp`` is the instant the record became knowable under the rule its
    schedule was made with, never earlier. Delivered to strategies subscribed to
    ``observations`` (or to ``observations:<subject>``) that define
    ``on_observation``; what they ask for rests until each asset's next event,
    as a timer's orders do -- information is not a price.

    Attributes:
        delivery_id: ``"<set version>:<record id>"`` -- which set, which record.
        subject: What the record is about, by the source's key.
        record: The record itself: an
            :class:`~alphalab.alt_data.observation.ExternalObservation`,
            :class:`~alphalab.alt_data.information.InformationEvent` or
            :class:`~alphalab.alt_data.fundamentals.FundamentalObservation`.
            Typed by the protocol in ``alphalab.common`` they all satisfy,
            because this package imports nothing else.
    """

    delivery_id: str = ""
    subject: str = ""
    record: StampedRecord | None = None
