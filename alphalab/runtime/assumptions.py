"""What a run assumed about execution, stated beside its results (ledger EXE-002).

A simulated result is only as honest as its execution model, and until v3.10 a
default backtest was the most optimistic one there is and said nothing about it:
every order filled at the price that decided it, in full, with no cost of any
kind. :class:`ExecutionAssumptions` is the statement a result carries instead --
derived from the run's configuration, so it cannot disagree with what ran -- and
:attr:`ExecutionAssumptions.optimistic` names each optimistic assumption in force.

Nothing here changes how a run executes. The defaults are what they were; what
changed is that a result produced under them says so, and a strategy fingerprint
can carry the assumptions as research settings (:meth:`ExecutionAssumptions.settings`).
"""

from __future__ import annotations

from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, fields, is_dataclass, replace
from decimal import Decimal
from enum import Enum
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final

from alphalab.execution.costs import ExecutionCostModel
from alphalab.execution.latency import LatencyModel
from alphalab.execution.policy import (
    FillPolicy,
    FillTiming,
    ImmediateFill,
    LatencyPricing,
    SharedLiquidityCap,
    StrictLiquidityCappedFill,
)
from alphalab.execution.queue import QueueModel
from alphalab.runtime.exceptions import RuntimeValidationError

if TYPE_CHECKING:
    from alphalab.instrument.registry import InstrumentRegistry
    from alphalab.portfolio.account import Account
    from alphalab.runtime.execution_pipeline import ExecutionPipelineConfig, ExecutionRouting

__all__ = ["ExecutionAssumptions", "conservative_execution", "describe", "execution_assumptions"]


def describe(value: Any) -> str:
    """A deterministic description of a configuration object.

    A dataclass is written as its name and fields, recursively; a ``Decimal``
    as its exact text, an enum member by name, a primitive by ``repr``, a
    mapping or a set by its contents, and anything else by its qualified type
    name -- never by the default object ``repr``, which carries a memory address
    and so differs in every process.

    A mapping's entries and a set's members are written sorted by their own
    descriptions: two equal containers describe alike whatever order they were
    built in, and a set of strings, whose iteration order changes with the
    interpreter's hash seed, describes alike in every process. Until v4.0 a
    container was written by its type name alone, so a sizing model's per-asset
    volatilities or the sides a tax falls on did not reach the description that
    a restore compares and a run's identity records (ledger PER-009).
    """

    if is_dataclass(value) and not isinstance(value, type):
        body = ", ".join(f"{f.name}={describe(getattr(value, f.name))}" for f in fields(value))
        return f"{type(value).__qualname__}({body})"
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, Enum):
        return f"{type(value).__qualname__}.{value.name}"
    if value is None or isinstance(value, bool | int | float | str):
        return repr(value)
    if isinstance(value, tuple | list):
        return "(" + ", ".join(describe(item) for item in value) + ")"
    if isinstance(value, Mapping):
        entries = sorted(f"{describe(key)}: {describe(item)}" for key, item in value.items())
        return "{" + ", ".join(entries) + "}"
    if isinstance(value, AbstractSet):
        return "{" + ", ".join(sorted(describe(item) for item in value)) + "}"
    # A plain configuration class -- the commission and slippage models are
    # slotted classes, not dataclasses -- is written by its stored parameters,
    # so ``PercentageCommission(rate=0.001)`` and ``(rate=0.002)`` differ.
    stored = _stored(value)
    if stored:
        body = ", ".join(f"{name.lstrip('_')}={describe(item)}" for name, item in stored)
        return f"{type(value).__qualname__}({body})"
    return f"{type(value).__module__}.{type(value).__qualname__}"


def _stored(value: Any) -> list[tuple[str, Any]]:
    """The attributes an object stores, by slot or in its ``__dict__``, in a fixed order."""

    names: list[str] = []
    for cls in reversed(type(value).__mro__):
        slots = cls.__dict__.get("__slots__", ())
        names.extend([slots] if isinstance(slots, str) else list(slots))
    stored = [(name, getattr(value, name)) for name in names if hasattr(value, name)]
    if hasattr(value, "__dict__"):
        stored.extend(sorted(vars(value).items()))
    return stored


@dataclass(frozen=True, slots=True)
class ExecutionAssumptions:
    """How a run modelled execution.

    Attributes:
        routing: Where accepted orders executed. Under ``EXTERNAL`` routing
            nothing was simulated, and the fields below describe a model no
            order went through. Under ``ALGORITHMIC`` routing (v4.1.1) each
            order's children were simulated by them.
        fill_timing: When a simulated order filled.
        fill_policy: The fill policy, described.
        costs: The cost model every simulated fill was priced by, described --
            with the maker commission a resting fill pays instead, when one is
            set (v3.11), and each declared venue's model and the router among
            them, when venues are declared (v4.3, ADR-0061).
        latency: The latency model, described -- with ``pricing=`` and what it
            does, when a run declares that latency keeps an order from the market
            rather than only stamping its fill (v4.3, ADR-0060).
        frictionless: Whether every cost role charged nothing by construction
            (:attr:`~alphalab.execution.simulator.ExecutionSimulator.is_frictionless`).
            Never in a run whose fill policy walks the book, whose orders cross
            the spread it displays (v4.4, ADR-0086).
        unlimited_liquidity: Whether every order filled in full
            (:class:`~alphalab.execution.policy.ImmediateFill`).
        queue_model: The queue model that decided which resting limit orders
            had reached the front of their price level, described, or ``None``
            when the run declared none (v4.1.1, ledger FUT-011) -- see
            :attr:`passive_fills`.
        venue_conditions: What the run's instrument registry declared that
            shaped execution -- bands, halts, auctions and the books they were
            uncrossed from, a margin model, per-instrument margin, borrow, tick
            and settlement terms -- one sentence each, empty when it declared
            none (phase 5 execution-realism audit). Each is the caller's
            declaration, not verified against a venue; a manifest identifies
            them only with ``manifest_for_run(instruments=True)``. The last are
            how the account values its unsettled forwards (v4.4, ADR-0084) and
            each margin agreement it deals them under (ADR-0085), when it states
            them, since the run's figures rest on both; and what a fill policy
            that walks the book took its prices from (ADR-0086), when the run's
            does.
    """

    routing: ExecutionRouting
    fill_timing: FillTiming
    fill_policy: str
    costs: str
    latency: str
    frictionless: bool
    unlimited_liquidity: bool
    queue_model: str | None = None
    venue_conditions: tuple[str, ...] = ()

    @property
    def simulated(self) -> bool:
        """Whether a simulator executed the run's orders, whole or in children."""

        return self.routing.name in ("SIMULATED", "ALGORITHMIC", "NAMED")

    @property
    def optimistic(self) -> tuple[str, ...]:
        """Each optimistic assumption in force, in a sentence; empty if none."""

        if not self.simulated:
            return ()
        found: list[str] = []
        if self.fill_timing is FillTiming.SAME_EVENT:
            found.append(
                "orders fill at the price of the event that decided them (FillTiming.SAME_EVENT)"
            )
        if self.frictionless:
            found.append("execution costs nothing: no spread, slippage, impact, fees or tax")
        if self.unlimited_liquidity:
            found.append("liquidity is unlimited: every order fills in full (ImmediateFill)")
        return tuple(found)

    @property
    def passive_fills(self) -> str:
        """How a resting limit order's fills were decided, in a sentence (FUT-011).

        Not one of :attr:`optimistic`, which names what makes *every* simulated
        fill optimistic: this bears only on orders that rested at a limit, and
        a run that placed none is not made optimistic by it. Read it beside the
        figures of any run that did -- a market maker's, or one working passive
        orders.
        """

        if not self.simulated:
            return "resting orders were filled by their venue, not simulated"
        if self.queue_model is None:
            return (
                "a resting limit order filled when the market reached its limit, with no "
                "queue ahead of it -- optimistic for passive orders (no queue model)"
            )
        return (
            "a resting limit order filled only once its queue model put it at the front "
            f"of its price level: {self.queue_model}"
        )

    @property
    def liquidity_cap(self) -> str:
        """Whose a cap on what an event showed is, in a sentence (v4.5, V45-F10).

        Beside :attr:`optimistic`, as :attr:`passive_fills` is: it bears only on a run
        that had more than one order in an instrument at one event.
        """

        if not self.simulated:
            return "orders were filled by their venue, not simulated"
        if self.unlimited_liquidity:
            return "no cap: every order fills in full"
        if self.fill_policy.startswith(("LiquidityCappedFill(", "StrictLiquidityCappedFill(")):
            return (
                "each order's: two that met one event each took the share of it, which is more "
                "than one participant's (state a SharedLiquidityCap)"
            )
        return f"the fill policy's own: {self.fill_policy}"

    def settings(self) -> Mapping[str, str]:
        """The assumptions as research settings, keyed ``execution.*``.

        For :func:`~alphalab.lifecycle.fingerprint.research_configuration`: a
        strategy fingerprint that carries them identifies the execution model
        its evidence was measured under, not only the code.
        """

        settings = {
            "execution.routing": self.routing.name,
            "execution.fill_timing": self.fill_timing.value,
            "execution.fill_policy": self.fill_policy,
            "execution.costs": self.costs,
            "execution.latency": self.latency,
        }
        if self.queue_model is not None:
            # Present only when declared, so a run without one is identified
            # exactly as it was before queue models existed.
            settings["execution.queue_model"] = self.queue_model
        return MappingProxyType(settings)


#: What a run whose fill policy walks the book took its prices from, in a
#: sentence (ADR-0086). Among the venue's conditions for the reason the account's
#: forwards are: a field of its own would move every experiment's identity.
_WALKS_THE_BOOK: Final = (
    "orders that took liquidity traded at the prices their instrument's quotes and depth "
    "displayed, an execution at each and none twice, waiting while no displayed book stood; "
    "the spread and impact they paid are the book's, and the configured models of them were "
    "not charged"
)


def execution_assumptions(
    pipeline: ExecutionPipelineConfig,
    fill_policy: FillPolicy,
    queue_model: QueueModel | None = None,
) -> ExecutionAssumptions:
    """What a pipeline configured this way, with this fill policy and queue model, assumes."""

    simulator = pipeline.simulator
    costs = describe(simulator.costs)
    if simulator.maker_commission_model is not None:
        # What a resting fill pays instead -- a rebate, perhaps (ACC-007). Part
        # of the model the run's evidence was measured under, so part of what
        # identifies it; absent when not set, so every other run reads as it did.
        costs = f"{costs}; maker_commission={describe(simulator.maker_commission_model)}"
    frictionless = simulator.is_frictionless
    if pipeline.venues:
        # Each declared venue's model and the router among them price every
        # simulated order (ADR-0061): appended only when declared, as a maker
        # commission is, so a one-model run is identified as it was.
        costs = f"{costs}; venues={describe(dict(pipeline.venues))}"
        if pipeline.router is not None:
            costs = f"{costs}; router={describe(pipeline.router)}"
        frictionless = all(venue.simulator.is_frictionless for venue in pipeline.venues.values())
    walks = getattr(fill_policy, "walk", None) is not None
    if walks:
        frictionless = False
    policy = describe(fill_policy)
    if pipeline.remainder is not None:
        # What a partial fill leaves is part of the fill model the evidence was
        # measured under (ADR-0060). Appended only when declared, as a maker
        # commission is to the costs: the assumptions keep their shape, and
        # every experiment identity that holds them stays what it was.
        policy = f"{policy}; remainder={describe(pipeline.remainder)}"
    latency = describe(simulator.latency_model)
    if pipeline.latency_pricing is not LatencyPricing.STAMP:
        # Whether latency costs anything is part of the latency model the
        # evidence was measured under (ADR-0060): appended only when declared,
        # on the same terms as a remainder.
        latency = f"{latency}; pricing={pipeline.latency_pricing.value}"
    return ExecutionAssumptions(
        routing=pipeline.routing,
        fill_timing=pipeline.fill_timing,
        fill_policy=policy,
        costs=costs,
        latency=latency,
        frictionless=frictionless,
        unlimited_liquidity=isinstance(fill_policy, ImmediateFill),
        queue_model=None if queue_model is None else describe(queue_model),
        venue_conditions=(
            *_venue_conditions(pipeline.instruments),
            *_valuation_conditions(pipeline.account),
            *((_WALKS_THE_BOOK,) if walks else ()),
        ),
    )


def conservative_execution(
    pipeline: ExecutionPipelineConfig,
    *,
    costs: ExecutionCostModel,
    participation_rate: Decimal,
    latency: LatencyModel,
    shared: bool = False,
) -> tuple[ExecutionPipelineConfig, FillPolicy]:
    """``pipeline`` with the conservative choice stated in every execution role (ADR-0060).

    What a run measured to be believed would assume, where the defaults assume
    the generous thing (v4.3, D-V4):

    * ``NEXT_OPEN`` fill timing -- an order decided at one close trades at the
      next open, never at the price that decided it;
    * ``POST_LATENCY_EVENT`` latency pricing -- no order meets the market before
      ``latency`` has passed;
    * a :class:`~alphalab.execution.policy.StrictLiquidityCappedFill` at
      ``participation_rate`` -- no fill larger than that share of what the
      event showed, and data that shows no size refused rather than filled in
      full. With ``shared`` (v4.5) it is a
      :class:`~alphalab.execution.policy.SharedLiquidityCap`: that share is the
      run's, and not each order's. State it for a run that has more than one
      order at a time in an instrument; it is not the default because a run
      saved under the other is restored only with it.

    ``costs`` and ``latency`` become the simulator's cost and latency models;
    everything else ``pipeline`` states is kept. The three are required, and a
    cost model that charges nothing by construction is refused: a builder that
    invented costs would put a number nobody chose into a run. It changes no
    default. Its choices are what :func:`execution_assumptions` reports, whose
    :attr:`~ExecutionAssumptions.optimistic` is empty for its output.

    Returns:
        The configuration, and the fill policy to run it with.

    Raises:
        RuntimeValidationError: If ``costs`` charges nothing in every role.
        ExecutionValidationError: If ``participation_rate`` is not a ``Decimal``
            in ``(0, 1]``.
    """

    simulator = replace(pipeline.simulator, cost_model=costs, latency_model=latency)
    if simulator.is_frictionless:
        raise RuntimeValidationError(
            "A conservative execution states its costs, and this cost model charges nothing in "
            "every role: give it the spread, slippage, impact, commission, fees and tax the "
            "venue charges."
        )
    policy: FillPolicy = (
        SharedLiquidityCap(participation_rate, sizes_required=True)
        if shared
        else StrictLiquidityCappedFill(participation_rate)
    )
    configured = replace(
        pipeline,
        simulator=simulator,
        fill_timing=FillTiming.NEXT_OPEN,
        latency_pricing=LatencyPricing.POST_LATENCY_EVENT,
    )
    return configured, policy


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _valuation_conditions(account: Account) -> tuple[str, ...]:
    """How ``account`` values its unsettled forwards, and each agreement it margins them under.

    A sentence each, when it states them (ADR-0084, ADR-0085).

    Beside the venue's conditions rather than in a field of its own: an
    experiment's identity holds the assumptions whole, so a new field would move
    every one, and a sentence only a run that states a policy has moves its own.
    """

    valued = () if account.forwards is None else (account.forwards.statement,)
    return (*valued, *(agreement.statement for agreement in account.agreements))


def _venue_conditions(registry: InstrumentRegistry | None) -> tuple[str, ...]:
    """Each execution condition ``registry`` declares, in a sentence, in a fixed order.

    Not part of :meth:`ExecutionAssumptions.settings`: a statement beside the
    results, like :attr:`ExecutionAssumptions.passive_fills`, so no identity a
    fingerprint records moves.
    """

    if registry is None:
        return ()
    declared = " declared by the caller, not verified against a venue"
    found: list[str] = []
    controls = registry.controls
    if controls is not None:
        if controls.bands or controls.reference_bands:
            bands = len(controls.bands) + len(controls.reference_bands)
            locking = sum(1 for b in controls.bands if b.locks) + sum(
                1 for b in controls.reference_bands if b.locks
            )
            locks = f", {locking} with nobody to trade with at its limit," if locking else ""
            found.append(f"{_count(bands, 'price band', 'price bands')}{locks}{declared}")
        if controls.halts:
            auctions = [h for h in controls.halts if h.auction]
            computed = sum(1 for h in auctions if h.uncross is not None)
            found.append(
                f"{_count(len(controls.halts), 'trading halt', 'trading halts')}, "
                f"{len(auctions)} reopening by auction ({computed} uncrossed from published "
                f"interest, {len(auctions) - computed} at the first print){declared}"
            )
        if controls.auction_books:
            assets = len({book.asset_id for book in controls.auction_books})
            found.append(
                f"published auction interest for {_count(assets, 'instrument', 'instruments')} "
                f"({_count(len(controls.auction_books), 'book', 'books')}){declared}; no depth "
                "beyond it is inferred"
            )
        if controls.indications:
            assets = len({i.asset_id for i in controls.indications})
            found.append(
                f"published auction indications for {_count(assets, 'instrument', 'instruments')} "
                f"({_count(len(controls.indications), 'indication', 'indications')}){declared}"
            )
        if controls.short_sale_tests:
            tests = _count(
                len(controls.short_sale_tests), "short-sale price test", "short-sale price tests"
            )
            found.append(f"{tests}{declared}")
    if registry.margin_model is not None:
        found.append(f"margin model {type(registry.margin_model).__qualname__}{declared}")
    for term, label in (
        ("margin", "margin terms"),
        ("borrow", "borrow terms"),
        ("tick", "tick sizes"),
        ("settlement", "settlement conventions"),
        ("resale", "days before what was bought may be sold"),
    ):
        n = sum(1 for record in registry.instruments.values() if getattr(record, term) is not None)
        if n:
            found.append(f"{label} on {_count(n, 'instrument', 'instruments')}{declared}")
    odd = sum(
        1
        for record in registry.instruments.values()
        if record.economics is not None
        and record.economics.lot is not None
        and record.economics.lot.closes_remainder
    )
    changing = sum(1 for record in registry.instruments.values() if record.revisions)
    if changing:
        changes = sum(len(record.revisions) for record in registry.instruments.values())
        found.append(
            f"{_count(changes, 'change', 'changes')} of terms on "
            f"{_count(changing, 'instrument', 'instruments')}, each from its instant,{declared}"
        )
    if odd:
        found.append(
            f"sales of an odd remainder on {_count(odd, 'instrument', 'instruments')}{declared}"
        )
    return tuple(found)
