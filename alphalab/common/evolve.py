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

A class marked :func:`transient` is a clonable class's private working copy:
a subclass adding nothing, whose one instance a step makes from a published
state and owns until it publishes it. :func:`evolve` changes that instance in
place -- the step's intermediate states, which nothing but its next
transition reads, are never built -- and the step publishes it by making it
an instance of the clonable class again, which it never changes after
(ADR-0081). An instance of any other class is copied exactly as before.
"""

from __future__ import annotations

import dataclasses
import operator
import types
from collections.abc import Callable
from typing import Any, Final

__all__ = ["clonable", "evolve", "slot_init", "transient"]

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
_set: Final = object.__setattr__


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


class _InPlace(frozenset[str]):
    """A :func:`transient` class's field names: :func:`evolve` changes its instance in place."""


def transient[C: type](cls: C) -> C:
    """Mark ``cls`` as the private working copy of the clonable class it subclasses.

    Its instances are changed in place by :func:`evolve`: whoever makes one owns
    it, never lets it be reached until it is published, and publishes it by
    assigning it the clonable class (ADR-0081). ``cls`` adds nothing to that
    class -- ``__slots__ = ()`` and no fields -- so the two share one layout
    and the assignment is allowed.

    Raises:
        TypeError: If ``cls`` does not directly subclass a :func:`clonable`
            class, or adds anything to it.
    """

    base = cls.__mro__[1]
    names = _CLONABLE.get(base)
    if names is None or type(names) is _InPlace:
        raise TypeError(f"{cls.__qualname__} does not subclass a clonable class")
    added = set(cls.__dict__) - {
        "__module__",
        "__qualname__",
        "__doc__",
        "__slots__",
        "__firstlineno__",
        "__static_attributes__",
    }
    if cls.__dict__.get("__slots__") != () or added:
        raise TypeError(f"{cls.__qualname__} adds to {base.__qualname__}: {sorted(added)}")
    _CLONABLE[cls] = _InPlace(names)
    return cls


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

    defaults: tuple[Any, ...] = generated.__defaults__ or ()  # type: ignore[union-attr]
    first_default = len(names) - len(defaults)
    this = "__dataclass_self__" if "self" in names else "self"
    cells: dict[str, Any] = {}
    body: list[str] = []
    for index, item in enumerate(declared):
        slot = next((k.__dict__[item.name] for k in cls.__mro__ if item.name in k.__dict__), None)
        if type(slot) is not types.MemberDescriptorType:
            raise TypeError(f"{cls.__qualname__}.{item.name} is not held in a slot")
        cells[f"__set_{index}__"] = slot.__set__
        value = item.name
        if item.default_factory is not dataclasses.MISSING:
            # The generated __init__'s default for this parameter is dataclasses'
            # marker for "not passed"; the factory is called when it is seen.
            cells[f"__factory_{index}__"] = item.default_factory
            cells[f"__absent_{index}__"] = defaults[index - first_default]
            value = f"__factory_{index}__() if {item.name} is __absent_{index}__ else {item.name}"
        body.append(f"        __set_{index}__({this}, {value})")
    if cells.keys() & set(names):
        raise TypeError(f"{cls.__qualname__} names a field as this builds its own names")
    if hasattr(cls, "__post_init__"):
        body.append(f"        {this}.__post_init__()")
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
    init.__defaults__ = generated.__defaults__  # type: ignore[union-attr]
    init.__kwdefaults__ = generated.__kwdefaults__  # type: ignore[union-attr]
    try:
        init.__annotations__ = dict(generated.__annotations__)
    except NameError:  # pragma: no cover -- an annotation not yet evaluable (3.14): kept lazy
        init.__annotate__ = generated.__annotate__  # type: ignore[union-attr]
    _SLOT_INIT[cls] = generated  # type: ignore[assignment]
    cls.__init__ = init  # type: ignore[misc]
    return cls


def evolve[T](instance: T, /, **changes: Any) -> T:
    """``dataclasses.replace(instance, **changes)``, computed the same way, faster.

    Raises:
        Whatever :func:`dataclasses.replace` raises for the same arguments.
    """

    cls = type(instance)
    names = _CLONABLE.get(cls)
    if names is not None and changes.keys() <= names:
        if names.__class__ is _InPlace:
            # A step's private working copy, changed where it is (ADR-0081).
            instance.__dict__.update(changes)
            return instance
        # The copy's dictionary is the instance's merged with the changes, in its
        # fields' order, given to it whole: on CPython 3.13 and 3.14 asking a new
        # instance for its dictionary and filling it cost half again as much
        # (v4.3, WS-15, TD-141).
        clone = _new(cls)
        _set(clone, "__dict__", instance.__dict__ | changes)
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
