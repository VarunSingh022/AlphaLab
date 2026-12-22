"""A state constructed by its dictionary, whole; an order's next state, field by field.

v4.4, FUT-054, D-16. :func:`~alphalab.common.evolve.clonable` already copies the
eight execution-path states by giving the copy a dictionary; it now gives their
class an ``__init__`` that hands one over too, where the generated one writes a
field at a time. That is the generated constructor's own result only while it
takes the same arguments, calls the same factories, leaves a subclass's instance
to the generated one, and refuses what it refuses -- which these tests hold it
to, against the generated constructor itself.

An order's transitions read its eighteen fields into a list to change five; they
now build the next order from the fields directly, and are held here to
:func:`dataclasses.replace`.
"""

from __future__ import annotations

import dataclasses
import inspect
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from decimal import Decimal
from types import MappingProxyType
from typing import Any

import pytest

from alphalab.common.evolve import _CLONABLE, clonable, evolve
from alphalab.common.order_terms import TimeInForce
from alphalab.core.enums import OrderStatus, OrderType, Side
from alphalab.oms.ids import OrderId
from alphalab.oms.order import Order, _moved
from alphalab.oms.state import OMSState
from alphalab.strategy.context import StrategyContext
from tests.integration.harness import context_factory
from tests.regression.test_spine_states_cloned_td126 import THE_STATES, _instances

STATES = sorted(THE_STATES, key=lambda cls: cls.__name__)


def _generated(cls: type) -> Callable[..., None]:
    """The ``__init__`` dataclasses wrote for ``cls``, which its own still calls for a subclass."""

    found: Callable[..., None] = inspect.getclosurevars(cls.__init__).nonlocals["__generated__"]  # type: ignore[misc]
    assert found.__code__.co_filename == "<string>"
    return found


def _built(cls: type, *args: Any, **kwargs: Any) -> Any:
    """What the generated constructor builds for the same arguments."""

    instance: Any = object.__new__(cls)
    _generated(cls)(instance, *args, **kwargs)
    return instance


@pytest.fixture(scope="module")
def instances() -> dict[type, Any]:
    return {type(instance): instance for instance in _instances()}


# --- the eight states ------------------------------------------------------------------


@pytest.mark.parametrize("cls", STATES, ids=lambda cls: cls.__name__)
def test_a_state_is_what_the_generated_constructor_builds(
    cls: type, instances: dict[type, Any]
) -> None:
    held = vars(instances[cls])
    names = [item.name for item in dataclasses.fields(cls)]
    assert list(held) == names
    for made, expected in (
        (cls(*held.values()), _built(cls, *held.values())),
        (cls(**held), _built(cls, **held)),
    ):
        assert type(made) is cls and made == expected == instances[cls]
        assert list(vars(made)) == list(vars(expected)) == names, "the fields, in their order"
        assert all(vars(made)[name] is held[name] for name in names)
        assert vars(made) is not vars(cls(**held)), "each has a dictionary of its own"


@pytest.mark.parametrize("cls", STATES, ids=lambda cls: cls.__name__)
def test_a_states_constructor_takes_and_describes_what_it_did(cls: type) -> None:
    made, generated = cls.__init__, _generated(cls)  # type: ignore[misc]

    assert inspect.signature(made) == inspect.signature(generated)
    assert made.__defaults__ == generated.__defaults__
    assert made.__kwdefaults__ == generated.__kwdefaults__
    assert made.__annotations__ == generated.__annotations__
    assert made.__qualname__ == generated.__qualname__ == f"{cls.__qualname__}.__init__"
    assert made.__module__ == generated.__module__


def test_a_default_is_made_for_each_instance_that_does_not_pass_one() -> None:
    given = {
        name: value
        for name, value in vars(context_factory("s")).items()
        if name not in {"history", "universe", "holdings"}
    }
    first, second = StrategyContext(**given), StrategyContext(**given)

    assert first.history is not second.history and type(first.history) is type(second.history)
    assert vars(OMSState()) is not vars(OMSState())
    assert OMSState() == _built(OMSState)


@pytest.mark.parametrize(
    ("arguments", "named"),
    [
        (((), {}), "missing 7 required positional arguments"),
        (((1, 2), {"nope": 1}), "unexpected keyword argument 'nope'"),
        (((1, 2), {"portfolio": 1}), "multiple values for argument 'portfolio'"),
        ((tuple(range(11)), {}), "takes from 8 to 11 positional arguments but 12 were given"),
    ],
)
def test_arguments_it_cannot_take_are_refused_as_the_generated_one_refuses_them(
    arguments: tuple[tuple[Any, ...], dict[str, Any]], named: str
) -> None:
    args, kwargs = arguments
    with pytest.raises(TypeError, match=named) as made:
        StrategyContext(*args, **kwargs)
    with pytest.raises(TypeError) as generated:
        _built(StrategyContext, *args, **kwargs)

    assert str(made.value) == str(generated.value)


def test_a_state_is_still_frozen() -> None:
    state = OMSState()

    with pytest.raises(dataclasses.FrozenInstanceError):
        state.orders = None  # type: ignore[misc,assignment]


def test_a_subclass_is_built_by_the_generated_constructor() -> None:
    """What it wrote before calling the constructor stays: only a state itself is given whole."""

    class Named(StrategyContext):
        def __init__(self, name: str, **fields: Any) -> None:
            object.__setattr__(self, "name", name)
            super().__init__(**fields)

    held = vars(context_factory("s"))
    named = Named("mine", **held)

    assert named.name == "mine"  # type: ignore[attr-defined]
    assert {k: v for k, v in vars(named).items() if k != "name"} == held


# --- what clonable gives a class -------------------------------------------------------


def test_factories_defaults_and_a_field_named_self_are_as_dataclasses_has_them() -> None:
    @clonable
    @dataclass(frozen=True)
    class Plain:
        self: int
        many: list[int] = field(default_factory=list)
        few: int = 3

    try:
        first, second = Plain(1), Plain(self=1)
        assert (first.self, first.many, first.few) == (1, [], 3) and first == second
        assert first.many is not second.many, "the factory is called for each"
        assert Plain(1, [2]).many == [2] and Plain(1, few=5).few == 5
        assert evolve(first, few=9).many is first.many
    finally:
        del _CLONABLE[Plain]


def test_a_class_with_a_keyword_only_field_keeps_its_own_constructor() -> None:
    """The replacement would take the field by position; the copy is still by dictionary."""

    @clonable
    @dataclass(frozen=True)
    class Keyed:
        a: int
        b: int = field(default=2, kw_only=True)

    try:
        kept = inspect.signature(Keyed).parameters["b"]
        assert kept.kind is inspect.Parameter.KEYWORD_ONLY and kept.default == 2
        with pytest.raises(TypeError, match="positional argument"):
            Keyed(1, 5)  # type: ignore[call-arg]
        assert evolve(Keyed(1, b=5), a=7) == Keyed(7, b=5)
    finally:
        del _CLONABLE[Keyed]


def test_a_class_whose_field_takes_one_of_the_builders_names_is_refused_whole() -> None:
    """Refused before anything is recorded: neither its constructor nor its copying changes."""

    @dataclass(frozen=True)
    class Clash:
        __give__: int

    kept = Clash.__init__
    with pytest.raises(TypeError, match="names a field as this builds its own names"):
        clonable(Clash)

    assert Clash not in _CLONABLE and Clash.__init__ is kept


# --- an order's next state -------------------------------------------------------------


def _order(cls: type[Order] = Order, **changes: Any) -> Order:
    """An order with every field its own value, so an exchanged pair cannot agree by chance."""

    given: dict[str, Any] = {
        "order_id": OrderId.generate(),
        "strategy_id": "strategy",
        "asset_id": "asset",
        "side": Side.SELL,
        "order_type": OrderType.STOP_LIMIT,
        "status": OrderStatus.ACCEPTED,
        "quantity": Decimal("9"),
        "filled_quantity": Decimal("4"),
        "remaining_quantity": Decimal("5"),
        "limit_price": Decimal("101.5"),
        "stop_price": Decimal("102.5"),
        "average_fill_price": Decimal("100.25"),
        "created_at": 1.5,
        "updated_at": 2.5,
        "metadata": MappingProxyType({"k": "v"}),
        "time_in_force": TimeInForce.GTD,
        "expire_at": 99.5,
        "triggered_at": 3.5,
    }
    assert set(given) == {item.name for item in dataclasses.fields(Order)}
    return cls(**{**given, **changes})


class _Tagged(Order):
    """An order of a host application's own."""

    __slots__ = ()


@pytest.mark.parametrize("cls", [Order, _Tagged])
def test_an_orders_next_state_is_what_replace_builds(cls: type[Order]) -> None:
    order = _order(cls)
    moved = _moved(
        order, OrderStatus.FILLED, Decimal("6"), Decimal("3"), Decimal("100.75"), timestamp=7.5
    )

    assert type(moved) is cls
    assert moved == replace(
        order,
        status=OrderStatus.FILLED,
        filled_quantity=Decimal("6"),
        remaining_quantity=Decimal("3"),
        average_fill_price=Decimal("100.75"),
        updated_at=7.5,
    )
    for item in dataclasses.fields(Order):
        if item.name not in {
            "status",
            "filled_quantity",
            "remaining_quantity",
            "average_fill_price",
            "updated_at",
        }:
            assert getattr(moved, item.name) is getattr(order, item.name)


@pytest.mark.parametrize("cls", [Order, _Tagged])
@pytest.mark.parametrize(
    ("before", "transition", "changed"),
    [
        (
            {"status": OrderStatus.PENDING},
            lambda o: o.accept(7.5),
            {"status": OrderStatus.ACCEPTED},
        ),
        # An order that has traded cannot be rejected.
        (
            {"status": OrderStatus.PENDING, "filled_quantity": Decimal("0")},
            lambda o: o.reject(7.5),
            {"status": OrderStatus.REJECTED},
        ),
        ({}, lambda o: o.cancel(7.5), {"status": OrderStatus.CANCELLED}),
        ({}, lambda o: o.expire(7.5), {"status": OrderStatus.EXPIRED}),
        (
            {},
            lambda o: o.partial_fill(Decimal("2"), Decimal("103.25"), 7.5),
            {
                "status": OrderStatus.PARTIALLY_FILLED,
                "filled_quantity": Decimal("6"),
                "remaining_quantity": Decimal("3"),
                "average_fill_price": Decimal("101.25"),
            },
        ),
        (
            {},
            lambda o: o.fill(Decimal("5"), Decimal("104.75"), 7.5),
            {
                "status": OrderStatus.FILLED,
                "filled_quantity": Decimal("9"),
                "remaining_quantity": Decimal("0"),
                "average_fill_price": Decimal("102.75"),
            },
        ),
    ],
    ids=["accept", "reject", "cancel", "expire", "partial_fill", "fill"],
)
def test_each_transition_changes_what_it_changes_and_nothing_else(
    cls: type[Order],
    before: dict[str, Any],
    transition: Callable[[Order], Order],
    changed: dict[str, Any],
) -> None:
    order = _order(cls, **before)
    after = transition(order)

    assert type(after) is cls
    assert after == replace(order, updated_at=7.5, **changed)
    assert order == _order(cls, **before, order_id=order.order_id), "the order it was stands"
