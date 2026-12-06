"""Frozen slotted dataclasses built through their slots, as dataclasses builds them (v4.3, TD-132).

A frozen dataclass's generated ``__init__`` writes each field with
``object.__setattr__``, which looks the field up on the class every time, and
the spine builds some eighty such objects a record: its orders, positions,
events and views. A class marked :func:`~alphalab.common.evolve.slot_init` is
given the same ``__init__`` writing each field through its slot descriptor. These
tests hold every marked class to the ``__init__`` dataclasses generated for it --
kept in ``_SLOT_INIT`` -- by its signature, by what it builds or raises for the
same arguments, synthetic and recorded from real runs, and by the errors a wrong
call gets; and they pin which classes are marked.
"""

from __future__ import annotations

import dataclasses
import importlib
import inspect
from collections import defaultdict
from collections.abc import Callable
from dataclasses import InitVar, dataclass, field
from decimal import Decimal
from typing import Any, ClassVar

import pytest

from alphalab.backtesting import BacktestEngine, ReplayBacktest
from alphalab.common import evolve as evolve_module
from alphalab.common.evolve import _SLOT_INIT, evolve, slot_init
from alphalab.market import Bar, MarketEngine, TimeFrame
from tests.integration.harness import context_factory, scripted_run

STRATEGY = "00000000-0000-4000-8000-000000000132"
ASSET = "00000000-0000-4000-8000-000000000133"

#: The modules whose every event is marked: each is built on the steps its
#: siblings are, so a new one is marked with them.
EVENT_MODULES = (
    "alphalab.allocation.events",
    "alphalab.execution.events",
    "alphalab.market.events",
    "alphalab.oms.events",
    "alphalab.portfolio.events",
    "alphalab.risk.events",
)

#: The other classes a record on the spine's four benchmark paths builds.
SPINE_CLASSES = (
    "alphalab.allocation.events.AllocationStarted",
    "alphalab.analytics.attribution.TradeRecord",
    "alphalab.analytics.engine.PortfolioSnapshot",
    "alphalab.common.ids.IdStreamPosition",
    "alphalab.common.order_terms.OrderTerms",
    "alphalab.core.contribution.StrategyContribution",
    "alphalab.core.fill.Fill",
    "alphalab.core.order_request.OrderRequest",
    "alphalab.core.trade.Trade",
    "alphalab.execution.costs.CostContext",
    "alphalab.execution.costs.ExecutionCosts",
    "alphalab.execution.fill.OrderInstruction",
    "alphalab.execution.policy.FillDecision",
    "alphalab.execution.policy.LiquidityContext",
    "alphalab.execution.report.ExecutionReport",
    "alphalab.market.quote.Quote",
    "alphalab.oms.book.OrderBook",
    "alphalab.oms.ids.OrderId",
    "alphalab.oms.order.Order",
    "alphalab.portfolio.amounts.CurrencyAmounts",
    "alphalab.portfolio.book.CurrencyTotals",
    "alphalab.portfolio.cash.CashLedger",
    "alphalab.portfolio.engine.PortfolioState",
    "alphalab.portfolio.ledger.TransactionLedger",
    "alphalab.portfolio.position.Position",
    "alphalab.portfolio.transaction.Transaction",
    "alphalab.portfolio.valuation.PortfolioValuationSnapshot",
    "alphalab.replay.events.ReplayAdvanced",
    "alphalab.replay.replay.ReplayStepResult",
    "alphalab.replay.state.ReplayState",
    "alphalab.risk.decision.RiskDecision",
    "alphalab.risk.exposure.ExposureStatus",
    "alphalab.risk.margin.MarginStatus",
    "alphalab.risk.projection.RiskProjection",
    "alphalab.runtime._pipeline.common._Routed",
    "alphalab.runtime.context_views.HistoryView",
    "alphalab.runtime.context_views.MarketView",
    "alphalab.runtime.context_views.OrderView",
    "alphalab.runtime.context_views.PortfolioView",
    "alphalab.runtime.context_views.RiskView",
    "alphalab.runtime.context_views.UniverseView",
    "alphalab.runtime.execution_pipeline.ExecutionPipelineResult",
    "alphalab.runtime.run.RunStep",
    "alphalab.strategy.events.Intent",
)


def _class(dotted: str) -> type:
    module, _, name = dotted.rpartition(".")
    found = getattr(importlib.import_module(module), name)
    assert isinstance(found, type)
    return found


def _eligible(cls: type) -> bool:
    """A frozen slotted dataclass with fields whose generated ``__init__`` takes exactly them."""

    params = getattr(cls, "__dataclass_params__", None)
    if params is None or not params.frozen or "__slots__" not in cls.__dict__:
        return False
    names = [item.name for item in dataclasses.fields(cls)]
    code = cls.__dict__["__init__"].__code__
    return (
        bool(names)
        and not code.co_kwonlyargcount
        and (list(code.co_varnames[1 : code.co_argcount]) == names)
    )


for _dotted in SPINE_CLASSES:
    _class(_dotted)  # imports every module, so _SLOT_INIT holds every marked class
for _module in EVENT_MODULES:
    importlib.import_module(_module)
MARKED = sorted(_SLOT_INIT, key=lambda cls: f"{cls.__module__}.{cls.__qualname__}")


def _ids(cls: type) -> str:
    return cls.__qualname__


# -- which classes are marked ---------------------------------------------------


def test_every_event_of_the_spines_event_modules_is_marked() -> None:
    unmarked = []
    for name in EVENT_MODULES:
        module = importlib.import_module(name)
        for value in vars(module).values():
            is_event = isinstance(value, type) and value.__module__ == name
            if is_event and _eligible(value) and value not in _SLOT_INIT:
                unmarked.append(value.__qualname__)
    assert unmarked == []


@pytest.mark.parametrize("dotted", SPINE_CLASSES)
def test_every_class_a_spine_record_builds_is_marked(dotted: str) -> None:
    assert _class(dotted) in _SLOT_INIT


# -- what slot_init admits ------------------------------------------------------


def test_only_a_frozen_slotted_dataclass_whose_init_it_can_build_is_admitted() -> None:
    class Plain:
        __slots__ = ("a",)

    @dataclass(slots=True)
    class Mutable:
        a: int

    @dataclass(frozen=True)
    class Unslotted:
        a: int

    @dataclass(frozen=True, slots=True)
    class WithInitVar:
        a: int
        b: InitVar[int]

    @dataclass(frozen=True, slots=True)
    class OutsideInit:
        a: int
        b: int = field(init=False, default=0)

    @dataclass(frozen=True, slots=True)
    class KeywordOnly:
        a: int
        b: int = field(kw_only=True, default=0)

    @dataclass(frozen=True, slots=True, init=False)
    class OwnInit:
        a: int

        def __init__(self, a: int) -> None:
            object.__setattr__(self, "a", a)

    @dataclass(frozen=True)
    class LooseBase:
        a: int = 1

    @dataclass(frozen=True)
    class EmptySlots(LooseBase):
        # Its one field is held in the instance dictionary it inherits, not a slot.
        __slots__ = ()

    @dataclass(frozen=True, slots=True)
    class Clashing:
        __set_0__: int

    refusals = (Plain, Mutable, Unslotted, WithInitVar, OutsideInit, KeywordOnly, OwnInit)
    for refused in (*refusals, EmptySlots):
        with pytest.raises(TypeError):
            slot_init(refused)
        assert refused not in _SLOT_INIT
    with pytest.raises(TypeError, match="names a field"):
        slot_init(Clashing)


# -- the signature --------------------------------------------------------------


@pytest.mark.parametrize("cls", MARKED, ids=_ids)
def test_the_signature_is_the_generated_inits(cls: type) -> None:
    generated = _SLOT_INIT[cls]
    built: Callable[..., None] = cls.__dict__["__init__"]
    assert built is not generated
    assert str(inspect.signature(built)) == str(inspect.signature(generated))
    unbound = inspect.signature(generated)
    unbound = unbound.replace(parameters=list(unbound.parameters.values())[1:])
    assert str(inspect.signature(cls)) == str(unbound)
    for name, parameter in inspect.signature(generated).parameters.items():
        mirrored = inspect.signature(built).parameters[name]
        assert mirrored.kind is parameter.kind
        assert mirrored.default is parameter.default, name
    assert built.__qualname__ == generated.__qualname__
    assert built.__module__ == generated.__module__
    assert built.__doc__ == generated.__doc__


# -- what it builds -------------------------------------------------------------


_UNSET = object()


def _slots(instance: object) -> dict[str, object]:
    names = {
        name
        for klass in type(instance).__mro__
        for name in (
            (klass.__dict__.get("__slots__", ()),)
            if isinstance(klass.__dict__.get("__slots__", ()), str)
            else klass.__dict__.get("__slots__", ())
        )
        if name not in ("__weakref__", "__dict__")
    }
    return {name: getattr(instance, name, _UNSET) for name in sorted(names)}


def _outcome(build: Callable[..., object], *args: Any, **kwargs: Any) -> tuple[object, ...]:
    """What ``build(*args, **kwargs)`` built, every slot read, or what it raised."""

    try:
        built = build(*args, **kwargs)
    except Exception as refused:  # the refusal is the outcome compared
        return ("raised", type(refused), str(refused))
    return ("built", type(built), _slots(built))


def _same(built: tuple[object, ...], generated: tuple[object, ...]) -> None:
    assert built[:2] == generated[:2], (built, generated)
    if built[0] == "raised":
        assert built[2] == generated[2]
        return
    ours, theirs = built[2], generated[2]
    assert isinstance(ours, dict) and isinstance(theirs, dict)
    assert ours.keys() == theirs.keys()
    for name in ours:
        mine, other = ours[name], theirs[name]
        # Passed values are the very objects; a factory's or a __post_init__'s
        # are built afresh by each, and equal.
        assert mine is other or (type(mine) is type(other) and mine == other), name


def _generated_build(cls: type, *args: Any, **kwargs: Any) -> object:
    instance: object = object.__new__(cls)
    _SLOT_INIT[cls](instance, *args, **kwargs)
    return instance


class _Token:
    """An argument nothing could mistake for another: equal only to itself."""

    def __init__(self, label: str) -> None:
        self.label = label

    def __repr__(self) -> str:
        return f"<{self.label}>"


@pytest.mark.parametrize("cls", MARKED, ids=_ids)
def test_synthetic_arguments_build_or_raise_as_the_generated_init(cls: type) -> None:
    declared = dataclasses.fields(cls)
    tokens = [_Token(item.name) for item in declared]
    required = [
        item.name
        for item in declared
        if item.default is dataclasses.MISSING and item.default_factory is dataclasses.MISSING
    ]
    calls: list[tuple[tuple[object, ...], dict[str, object]]] = [
        (tuple(tokens), {}),
        ((), {item.name: token for item, token in zip(declared, tokens, strict=True)}),
        ((), {name: _Token(name) for name in required}),
    ]
    for args, kwargs in calls:
        _same(_outcome(cls, *args, **kwargs), _outcome(_generated_build, cls, *args, **kwargs))


@pytest.mark.parametrize("cls", MARKED, ids=_ids)
def test_a_wrong_call_is_refused_as_the_generated_init_refuses_it(cls: type) -> None:
    count = len(dataclasses.fields(cls))
    for args, kwargs in (
        ((), {}),
        (tuple(_Token(str(i)) for i in range(count + 1)), {}),
        ((), {"not_a_field": 1}),
    ):
        _same(_outcome(cls, *args, **kwargs), _outcome(_generated_build, cls, *args, **kwargs))


def _recorded_calls(monkeypatch: pytest.MonkeyPatch) -> dict[type, list[tuple[Any, ...]]]:
    """Every marked class's constructor calls in a backtest, its replay and a bar."""

    calls: dict[type, list[tuple[Any, ...]]] = defaultdict(list)

    def recording(cls: type, init: Callable[..., None]) -> Callable[..., None]:
        def record(self: object, *args: Any, **kwargs: Any) -> None:
            if len(calls[cls]) < 40:
                calls[cls].append((args, kwargs))
            init(self, *args, **kwargs)

        return record

    for cls in MARKED:
        monkeypatch.setattr(cls, "__init__", recording(cls, cls.__dict__["__init__"]))

    plan = {2.0: Decimal("10"), 3.0: Decimal("5"), 5.0: Decimal("-8"), 7.0: Decimal("-7")}
    mids = [Decimal("100") + Decimal(i % 4) for i in range(9)]
    config, dataset, state = scripted_run(plan, mids, STRATEGY, ASSET)
    BacktestEngine.run(config, dataset, state, context_factory)
    ReplayBacktest.run(config, dataset, state, context_factory)
    bar = Bar(
        ASSET,
        1_600_000_000.0,
        Decimal("150"),
        Decimal("155"),
        Decimal("149"),
        Decimal("154"),
        Decimal("1000"),
        Decimal("152"),
        100,
        TimeFrame.M1,
    )
    MarketEngine.publish_bar(MarketEngine.reset(), bar)
    monkeypatch.undo()
    return calls


def test_every_call_a_run_makes_builds_what_the_generated_init_builds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _recorded_calls(monkeypatch)
    exercised = {cls for cls, made in calls.items() if made}
    for name in ("Order", "Position", "PortfolioState", "OrderId", "ReplayState", "BarClosed"):
        assert any(cls.__qualname__ == name for cls in exercised), name
    for cls, made in calls.items():
        for args, kwargs in made:
            built = _outcome(cls, *args, **kwargs)
            assert built[0] == "built", (cls, built)
            _same(built, _outcome(_generated_build, cls, *args, **kwargs))


# -- a test class of every shape the decorator admits ----------------------------


def test_defaults_factories_inheritance_and_post_init_are_the_generated_inits() -> None:
    @dataclass(frozen=True, slots=True)
    class Base:
        a: int
        b: str = "b"

    @slot_init
    @dataclass(frozen=True, slots=True)
    class Derived(Base):
        c: list[int] = field(default_factory=list)
        d: tuple[int, ...] = ()
        seen: ClassVar[list[object]] = []

        def __post_init__(self) -> None:
            Derived.seen.append(self)
            if self.a < 0:
                raise ValueError(f"a is {self.a}")

    generated = _SLOT_INIT[Derived]
    for args, kwargs in (((1,), {}), ((1, "x", [2], (3,)), {}), ((), {"a": 2, "c": [4]})):
        _same(
            _outcome(Derived, *args, **kwargs), _outcome(_generated_build, Derived, *args, **kwargs)
        )
    first, second = Derived(1), Derived(1)
    assert first.c == [] and first.c is not second.c, "a factory is called on every build"
    assert Derived.seen[-1] is second
    with pytest.raises(ValueError, match="a is -1"):
        Derived(-1)
    with pytest.raises(dataclasses.FrozenInstanceError):
        first.a = 3  # type: ignore[misc]
    changed = evolve(first, b="z")
    assert changed == dataclasses.replace(first, b="z") == Derived(1, "z")
    assert type(generated) is type(Derived.__init__)
    assert evolve_module._SLOT_INIT[Derived] is generated
