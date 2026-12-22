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

A frozen dataclass with ``__slots__`` cannot be copied that way: it has no
instance dictionary. Its generated ``__init__`` writes each field with
``object.__setattr__``, which looks the field up on the class each time -- most
of what building one costs, and the spine builds some eighty a record: its
orders, positions, events and views. A class marked :func:`slot_init` is given
the same ``__init__`` written each field through the field's own slot
descriptor instead (v4.3, WS-15): the same parameters, defaults and
annotations, the same fields in the same order, then ``__post_init__`` as
before.
"""

from __future__ import annotations

import dataclasses
import operator
import types
from collections.abc import Callable
from typing import Any, Final

__all__ = ["clonable", "evolve", "slot_init"]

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


#: Per :func:`clonable` class, what gives an instance of it its dictionary: the
#: setter of the class's own ``__dict__`` descriptor, which ``object.__setattr__``
#: looks up by name on every call (v4.4, FUT-054).
_CLONABLE: Final[dict[type, Callable[[Any, dict[str, Any]], None]]] = {}
_new: Final = object.__new__


def clonable[C: type](cls: C) -> C:
    """Mark a dataclass whose instances :func:`evolve` may copy by their dictionary.

    Its ``__init__`` is replaced by one that takes the same parameters and gives
    the new instance the same dictionary, whole, where the generated one writes a
    field at a time (v4.4, FUT-054). An instance of a subclass is still built by
    the generated one, which adds to whatever the subclass wrote before; so is
    every instance of a class with a keyword-only field.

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
    holder = next(k.__dict__["__dict__"] for k in cls.__mro__ if "__dict__" in k.__dict__)
    give = holder.__set__
    if not any(item.kw_only for item in declared):
        cells: dict[str, Any] = {"__cls__": cls, "__give__": give, "__generated__": init}
        names, this, values = _parameters(cls, init, cells)
        whole = ", ".join(f"{name!r}: {value}" for name, value in zip(names, values, strict=True))
        body = [
            f"        if type({this}) is __cls__:",
            f"            __give__({this}, {{{whole}}})",
            "        else:",
            f"            __generated__({', '.join([this, *names])})",
        ]
        cls.__init__ = _init(cls, init, this, names, body, cells)  # type: ignore[method-assign]
    _CLONABLE[cls] = give
    return cls


def _parameters(
    cls: type, generated: Any, cells: dict[str, Any]
) -> tuple[list[str], str, list[str]]:
    """Each field's name, the instance's, and what the generated ``__init__`` gives each field.

    A field with a ``default_factory`` has for its default dataclasses' marker for
    "not passed", and the factory is called when it is seen; both are put in
    ``cells`` for the text to name.
    """

    declared = dataclasses.fields(cls)
    names = [item.name for item in declared]
    defaults: tuple[Any, ...] = generated.__defaults__ or ()
    first_default = len(names) - len(defaults)
    values: list[str] = []
    for index, item in enumerate(declared):
        value = item.name
        if item.default_factory is not dataclasses.MISSING:
            cells[f"__factory_{index}__"] = item.default_factory
            cells[f"__absent_{index}__"] = defaults[index - first_default]
            value = f"__factory_{index}__() if {item.name} is __absent_{index}__ else {item.name}"
        values.append(value)
    return names, "__dataclass_self__" if "self" in names else "self", values


def _init(
    cls: type, generated: Any, this: str, names: list[str], body: list[str], cells: dict[str, Any]
) -> Any:
    """An ``__init__`` of ``body``, taking and describing what ``generated`` does."""

    if cells.keys() & set(names):
        raise TypeError(f"{cls.__qualname__} names a field as this builds its own names")
    source = (
        f"def __build__({', '.join(cells)}):\n"
        f"    def __init__({', '.join([this, *names])}):\n"
        + "\n".join(body or ["        pass"])
        + "\n    return __init__\n"
    )
    namespace: dict[str, Any] = {}
    # Built here from the class's own field names and nothing a caller supplies,
    # as dataclasses builds the __init__ it replaces.
    exec(source, {}, namespace)
    init = namespace["__build__"](**cells)
    init.__qualname__ = f"{cls.__qualname__}.__init__"
    init.__module__ = generated.__module__
    init.__doc__ = generated.__doc__
    init.__defaults__ = generated.__defaults__
    init.__kwdefaults__ = generated.__kwdefaults__
    try:
        init.__annotations__ = dict(generated.__annotations__)
    except NameError:  # pragma: no cover -- an annotation not yet evaluable (3.14): kept lazy
        init.__annotate__ = generated.__annotate__
    return init


#: Per :func:`slot_init` class, the ``__init__`` dataclasses generated for it, which
#: its own replaced: what the tests hold the replacement to.
_SLOT_INIT: Final[dict[type, Callable[..., None]]] = {}


def slot_init[C: type](cls: C) -> C:
    """Give a frozen, slotted dataclass its generated ``__init__``, each field written by its slot.

    The replacement takes the parameters the generated one takes, with the same
    defaults and annotations -- so :func:`inspect.signature` reads the same --
    writes the fields in declaration order, a ``default_factory`` called when its
    parameter is not passed, and then calls ``__post_init__`` when the class has
    one: everything the generated ``__init__`` does, each write a call of the
    field's slot descriptor rather than ``object.__setattr__``.

    Raises:
        TypeError: If ``cls`` is not a frozen dataclass with ``__slots__`` whose
            ``__init__`` is the one dataclasses generates and takes every field
            as an ordinary parameter: one with an init-only variable, a field
            outside ``__init__`` or a keyword-only field is refused.
    """

    if not dataclasses.is_dataclass(cls) or not cls.__dataclass_params__.frozen:  # type: ignore[attr-defined]
        raise TypeError(f"{cls.__qualname__} is not a frozen dataclass")
    if "__slots__" not in cls.__dict__:
        raise TypeError(f"{cls.__qualname__} has no __slots__")
    generated = cls.__dict__.get("__init__")
    if getattr(getattr(generated, "__code__", None), "co_filename", None) != "<string>":
        raise TypeError(f"{cls.__qualname__}'s __init__ is not the one dataclasses generates")
    declared = dataclasses.fields(cls)
    names = [item.name for item in declared]
    # The generated __init__ takes exactly the fields, in order, as ordinary
    # parameters: an init-only variable would add one, and a field outside
    # __init__ or a keyword-only field leave one out of them. A class variable
    # is none of these and changes nothing here.
    code = generated.__code__  # type: ignore[union-attr]
    if list(code.co_varnames[1 : code.co_argcount]) != names:
        raise TypeError(
            f"{cls.__qualname__} has an init-only variable, a field outside __init__ "
            "or a keyword-only field"
        )

    cells: dict[str, Any] = {}
    names, this, values = _parameters(cls, generated, cells)
    body: list[str] = []
    for index, (name, value) in enumerate(zip(names, values, strict=True)):
        slot = next((k.__dict__[name] for k in cls.__mro__ if name in k.__dict__), None)
        if type(slot) is not types.MemberDescriptorType:
            raise TypeError(f"{cls.__qualname__}.{name} is not held in a slot")
        cells[f"__set_{index}__"] = slot.__set__
        body.append(f"        __set_{index}__({this}, {value})")
    if hasattr(cls, "__post_init__"):
        body.append(f"        {this}.__post_init__()")
    cls.__init__ = _init(cls, generated, this, names, body, cells)  # type: ignore[misc]
    _SLOT_INIT[cls] = generated  # type: ignore[assignment]
    return cls


def evolve[T](instance: T, /, **changes: Any) -> T:
    """``dataclasses.replace(instance, **changes)``, computed the same way, faster.

    Raises:
        Whatever :func:`dataclasses.replace` raises for the same arguments.
    """

    cls = type(instance)
    give = _CLONABLE.get(cls)
    if give is not None:
        # The copy's dictionary is the instance's merged with the changes, in its
        # fields' order, given to it whole: on CPython 3.13 and 3.14 asking a new
        # instance for its dictionary and filling it cost half again as much
        # (v4.3, WS-15, TD-141). The instance's holds every field, so a change
        # naming none of them makes the merged one longer.
        held = instance.__dict__
        merged = held | changes
        if len(merged) == len(held):
            clone = _new(cls)
            give(clone, merged)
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
