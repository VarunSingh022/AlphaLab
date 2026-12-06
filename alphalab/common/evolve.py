"""``dataclasses.replace``, without re-reading the class on every call (ledger PRF-006).

Every engine here is pure: a transition returns a new frozen state, and the
states are dataclasses. :func:`dataclasses.replace` rebuilds one by walking the
class's field table -- checking each field's kind, whether it is ``init``, and
gathering keyword arguments -- on every call. On the execution path that walk
ran about thirty times per market event and was the largest single cost of a
backtest step, larger than any computation the step performs.

:func:`evolve` computes the walk once per class and then calls the constructor
positionally. Since M11 it reads every field's value in one call
(:func:`operator.attrgetter`) and overwrites only the changed ones, rather than
asking of each field whether it changed (TD-111). It is the same operation: the
constructor runs, so ``__post_init__`` validation runs, exactly as under
``replace``. Anything the fast form cannot express identically -- a class with
keyword-only fields or init-only variables, a change naming a field that is not
an ``__init__`` parameter, or a class that is not a dataclass -- goes to
:func:`dataclasses.replace` itself, which raises what it always raised.

A class marked :func:`clonable` -- the execution path's states, rebuilt more
often than anything else on it -- is copied by its instance dictionary instead
(v4.3, WS-15). That is what its constructor would build: :func:`clonable`
admits only a frozen dataclass whose generated ``__init__`` assigns each field
from its parameter and nothing else -- no ``__slots__``, no ``__post_init__``,
no field outside ``__init__``, no init-only variable -- so the copy and the
constructed object hold the same fields, compare equal and hash alike. A
change naming no field still goes to :func:`dataclasses.replace`, which raises.
"""

from __future__ import annotations

import dataclasses
import operator
from collections.abc import Callable
from typing import Any, Final

__all__ = ["clonable", "evolve"]

#: Per class, a reader of its ``__init__`` fields' values in order and each field's
#: position, or ``None`` for a class the fast form does not handle.
_PLANS: Final[dict[type, tuple[Callable[[Any], tuple[Any, ...]], dict[str, int]] | None]] = {}


def _reader(names: tuple[str, ...]) -> Callable[[Any], tuple[Any, ...]]:
    """Every named field's value, in order, read in one call (M11, TD-111)."""

    if not names:
        return lambda instance: ()
    if len(names) == 1:
        (name,) = names
        return lambda instance: (getattr(instance, name),)
    return operator.attrgetter(*names)


def _plan(cls: type) -> tuple[Callable[[Any], tuple[Any, ...]], dict[str, int]] | None:
    if not dataclasses.is_dataclass(cls):
        return None
    table = getattr(cls, "__dataclass_fields__", {})
    declared = dataclasses.fields(cls)
    # An init-only variable (or a class variable) is in the table but not a
    # field; replace() treats an init-only variable specially, so a class with
    # either takes the slow path rather than this module reading dataclasses'
    # private markers to tell them apart.
    if len(table) != len(declared):
        return None
    names: list[str] = []
    for item in declared:
        if not item.init:
            continue
        if item.kw_only:
            return None
        names.append(item.name)
    return _reader(tuple(names)), {name: index for index, name in enumerate(names)}


#: Per :func:`clonable` class, the names of its fields.
_CLONABLE: Final[dict[type, frozenset[str]]] = {}
_new: Final = object.__new__


def clonable[C: type](cls: C) -> C:
    """Mark a dataclass whose instances :func:`evolve` may copy by their dictionary.

    Raises:
        TypeError: If ``cls`` is not a frozen dataclass whose generated
            ``__init__`` only assigns its fields: one with ``__slots__``, a
            ``__post_init__``, a field outside ``__init__`` or an init-only
            variable, or an ``__init__`` of its own.
    """

    if not dataclasses.is_dataclass(cls) or not cls.__dataclass_params__.frozen:  # type: ignore[attr-defined]
        raise TypeError(f"{cls.__qualname__} is not a frozen dataclass")
    if "__slots__" in cls.__dict__ or hasattr(cls, "__post_init__"):
        raise TypeError(f"{cls.__qualname__} has __slots__ or a __post_init__")
    declared = dataclasses.fields(cls)
    table = cls.__dataclass_fields__
    if len(table) != len(declared) or not all(item.init for item in declared):
        raise TypeError(f"{cls.__qualname__} has a field outside __init__ or an init-only variable")
    init = cls.__dict__.get("__init__")
    if getattr(getattr(init, "__code__", None), "co_filename", None) != "<string>":
        raise TypeError(f"{cls.__qualname__}'s __init__ is not the one dataclasses generates")
    _CLONABLE[cls] = frozenset(item.name for item in declared)
    return cls


def evolve[T](instance: T, /, **changes: Any) -> T:
    """``dataclasses.replace(instance, **changes)``, computed the same way, faster.

    Raises:
        Whatever :func:`dataclasses.replace` raises for the same arguments.
    """

    cls = type(instance)
    names = _CLONABLE.get(cls)
    if names is not None and changes.keys() <= names:
        clone = _new(cls)
        state = clone.__dict__
        state.update(instance.__dict__)
        state.update(changes)
        return clone
    try:
        plan = _PLANS[cls]
    except KeyError:
        plan = _PLANS[cls] = _plan(cls)
    if plan is None:
        return dataclasses.replace(instance, **changes)  # type: ignore[type-var]
    read, position = plan
    values = list(read(instance))
    try:
        for name, value in changes.items():
            values[position[name]] = value
    except KeyError:
        # A change naming a field that is not an ``__init__`` parameter.
        return dataclasses.replace(instance, **changes)  # type: ignore[type-var]
    return cls(*values)
