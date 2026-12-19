"""The accounting context entered without its manager; orders rebuilt by evolve (v4.3, TD-129).

Every engine transition is decorated by
:func:`~alphalab.common.arithmetic.in_accounting_context` -- about fourteen a
record with a fill -- and it entered ``localcontext(ACCOUNTING_CONTEXT)``: an
object, two method calls and a ``with`` each time. It now keeps the current
context, makes a fresh copy of the accounting context current and restores the
kept one however the body ends, which is what ``localcontext`` does. These tests
hold the two to the same behaviour in every way a body can observe or change
its context. An order, eighteen fields, was rebuilt by asking each field whether
it changed; it is rebuilt by :func:`~alphalab.common.evolve.evolve`.
"""

from __future__ import annotations

import dataclasses
import threading
from collections.abc import Callable
from decimal import (
    ROUND_DOWN,
    Context,
    Decimal,
    DivisionByZero,
    Inexact,
    InvalidOperation,
    getcontext,
    localcontext,
    setcontext,
)
from functools import wraps
from typing import Any

import pytest

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT, in_accounting_context
from alphalab.oms.ids import OrderId
from alphalab.oms.order import _evolved
from tests.unit.oms.test_oms_snapshot import _order


def _with_localcontext[**P, R](function: Callable[P, R]) -> Callable[P, R]:
    """The decorator as it was until v4.3."""

    @wraps(function)
    def pinned(*args: P.args, **kwargs: P.kwargs) -> R:
        with localcontext(ACCOUNTING_CONTEXT):
            return function(*args, **kwargs)

    return pinned


DECORATORS = [in_accounting_context, _with_localcontext]


def _shape(context: Context) -> tuple[object, ...]:
    return (
        context.prec,
        context.rounding,
        context.Emin,
        context.Emax,
        context.capitals,
        context.clamp,
        sorted(signal.__name__ for signal, on in context.traps.items() if on),
        sorted(signal.__name__ for signal, on in context.flags.items() if on),
    )


@pytest.fixture(autouse=True)
def _a_context_of_the_callers_own() -> Any:
    saved = getcontext()
    caller = Context(prec=9, rounding=ROUND_DOWN, traps=[DivisionByZero])
    setcontext(caller)
    yield caller
    setcontext(saved)


@pytest.mark.parametrize("decorate", DECORATORS)
def test_the_body_runs_in_a_fresh_copy_of_the_accounting_context(
    decorate: Callable[..., Any], _a_context_of_the_callers_own: Context
) -> None:
    seen: list[Context] = []

    @decorate
    def body() -> None:
        seen.append(getcontext())

    body()
    body()

    first, second = seen
    assert first is not second, "each call has its own copy"
    for context in seen:
        assert context is not ACCOUNTING_CONTEXT and context is not _a_context_of_the_callers_own
        assert _shape(context) == _shape(ACCOUNTING_CONTEXT)


@pytest.mark.parametrize("decorate", DECORATORS)
def test_the_callers_context_is_current_again_however_the_body_ends(
    decorate: Callable[..., Any], _a_context_of_the_callers_own: Context
) -> None:
    before = _shape(_a_context_of_the_callers_own)
    failure = ValueError("the body failed")

    @decorate
    def returns() -> Decimal:
        return Decimal(1) / Decimal(3)

    @decorate
    def raises() -> None:
        raise failure

    assert returns() == ACCOUNTING_CONTEXT.divide(Decimal(1), Decimal(3))
    assert getcontext() is _a_context_of_the_callers_own
    with pytest.raises(ValueError) as raised:
        raises()
    assert raised.value is failure
    assert getcontext() is _a_context_of_the_callers_own
    assert _shape(_a_context_of_the_callers_own) == before


@pytest.mark.parametrize("decorate", DECORATORS)
def test_what_a_body_does_to_its_context_stays_in_it(
    decorate: Callable[..., Any], _a_context_of_the_callers_own: Context
) -> None:
    @decorate
    def meddles() -> None:
        context = getcontext()
        context.prec = 3
        context.traps[InvalidOperation] = False
        _ = Decimal(1) / Decimal(7)  # sets Inexact and Rounded

    @decorate
    def looks() -> tuple[object, ...]:
        return _shape(getcontext())

    meddles()

    assert looks() == _shape(ACCOUNTING_CONTEXT), "the next call starts afresh"
    assert getcontext() is _a_context_of_the_callers_own
    assert not _a_context_of_the_callers_own.flags[Inexact]
    assert _a_context_of_the_callers_own.prec == 9


@pytest.mark.parametrize("decorate", DECORATORS)
def test_a_nested_call_has_its_own_copy_and_restores_its_callers(
    decorate: Callable[..., Any],
) -> None:
    contexts: dict[str, Context] = {}

    @decorate
    def inner() -> None:
        contexts["inner"] = getcontext()
        getcontext().prec = 5

    @decorate
    def outer() -> int:
        contexts["outer"] = getcontext()
        inner()
        contexts["after"] = getcontext()
        return getcontext().prec

    assert outer() == ACCOUNTING_CONTEXT.prec
    assert contexts["inner"] is not contexts["outer"]
    assert contexts["after"] is contexts["outer"]


@pytest.mark.parametrize("decorate", DECORATORS)
def test_another_threads_context_is_untouched(decorate: Callable[..., Any]) -> None:
    observed: list[tuple[object, ...]] = []
    entered = threading.Event()
    leave = threading.Event()

    @decorate
    def holds() -> None:
        entered.set()
        leave.wait(5)

    worker = threading.Thread(target=holds)
    worker.start()
    entered.wait(5)
    observed.append(_shape(getcontext()))
    leave.set()
    worker.join()

    assert observed == [_shape(getcontext())]
    assert getcontext().prec == 9


def test_both_decorators_agree_on_every_observation() -> None:
    def trace(decorate: Callable[..., Any]) -> list[object]:
        record: list[object] = []

        @decorate
        def body(x: Decimal) -> Decimal:
            record.append(_shape(getcontext()))
            return x / Decimal(7)

        record.append(body(Decimal(10)))
        record.append(_shape(getcontext()))
        return record

    assert trace(in_accounting_context) == trace(_with_localcontext)


def test_an_order_is_rebuilt_as_replace_builds_it() -> None:
    order = _order(OrderId.generate())
    names = [item.name for item in dataclasses.fields(order)]
    for changed in ([], names[:1], names[-1:], names[::3], names):
        changes = {name: getattr(order, name) for name in changed}
        rebuilt = _evolved(order, **changes)
        assert rebuilt == dataclasses.replace(order, **changes)
        assert type(rebuilt) is type(order)
