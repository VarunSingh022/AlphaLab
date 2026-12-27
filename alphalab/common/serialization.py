"""Shared serialization helpers.

``dataclasses.asdict`` recurses into dataclasses, lists, tuples and dicts, and
falls back to ``copy.deepcopy`` for anything else. That fallback is wrong for
:class:`~alphalab.common.append_log.AppendOnlyLog`: a state's append-only history
would be deep-copied as an opaque object instead of being converted to a plain
sequence of dicts, and would then reach the JSON encoder as an unserializable
value. :func:`dataclass_to_dict` therefore does its own recursion, which is
``asdict``'s behaviour plus these rules:

* an ``AppendOnlyLog`` converts like the tuple it replaced,
* a ``MappingProxyType`` converts like the dict it wraps,
* a value that defines ``__serializable__`` converts as whatever that returns, and
* an :class:`~alphalab.common.instant.Instant` converts to its text, its count of
  nanoseconds, which the encoder would round to the nearest decimal (v4.4).

The proxy rule exists because ``MappingProxyType`` is **not** a ``dict``
subclass, so the ``isinstance(value, dict)`` branch below does not see one and
``asdict`` would deep-copy it. It is how a frozen dataclass holds a mapping
nobody can edit -- :class:`~alphalab.research.protocol.ResearchPayload` is the
first -- and such a field must persist as the object it stands for rather than
being refused at the encoder as an unknown type.

``__serializable__`` is how a type whose in-memory shape has no JSON form declares
one explicitly. :class:`~alphalab.oms.book.OrderBook` keys its orders by the
``OrderId`` dataclass, which JSON cannot use as an object key; rather than
weakening the typed identifier, or stringifying it at the boundary, the book
says what its serializable projection is (an ordered array of orders) and keeps
its typed keys in memory. Anything without such a projection still reaches the
encoder unchanged, and is still rejected there rather than stringified.

``__from_serializable__`` is its inverse, a classmethod that makes the value of what
JSON read back (v4.4, V44-F76). A class whose projection is not the object of its own
fields declares both when its values are to be a strategy's settings: nothing else can
say how its text is read (:mod:`alphalab.strategy.configuration`).
"""

from dataclasses import fields, is_dataclass
from decimal import Decimal
from types import MappingProxyType
from typing import Any, Protocol, cast, runtime_checkable

from alphalab.common.append_log import AppendOnlyLog
from alphalab.common.exceptions import AlphaLabSerializationError
from alphalab.common.instant import Instant


@runtime_checkable
class SupportsSerializable(Protocol):
    """A value that declares its own serializable projection."""

    def __serializable__(self) -> Any: ...


def _declares_projection(value: Any) -> bool:
    """Whether ``value``'s **class** declares ``__serializable__``.

    A plain attribute lookup on the type, and deliberately not
    ``isinstance(value, SupportsSerializable)``. That reads identically and costs
    enormously more: a ``runtime_checkable`` ``Protocol`` check runs through
    :func:`inspect.getattr_static`, which rebuilds a shadowed-dict view of the
    class for every value it is asked about. Profiled on a 1,600-event pipeline
    snapshot, that one line was ~60% of ``serialize`` -- 1,827,034 calls into
    ``inspect._shadowed_dict`` and 557,008 protocol checks, against 0.19s of
    actual JSON encoding. Reading the attribute off the type instead produces a
    **byte-identical payload** and measured 665.5ms against 2,419.5ms, a 3.64x
    reduction, on every snapshot in the repository.

    **The one behavioural difference, stated rather than glossed.**
    ``getattr_static`` also finds a ``__serializable__`` set on an *instance*;
    this finds only one declared on a class. Dunder lookup conventionally goes
    through the type -- ``len(x)`` does not consult ``x.__dict__['__len__']`` --
    so this is the more conventional reading, and no instance-level assignment
    exists anywhere in this repository: all seven declarations are ``def`` at
    class scope. A type that wants a projection declares one, which is what
    :class:`SupportsSerializable` documents.
    """

    return not isinstance(value, type) and hasattr(type(value), "__serializable__")


def _project(value: Any) -> Any:
    return _convert(value.__serializable__())


def _as_is(value: Any) -> Any:
    return value


def _log(value: Any) -> Any:
    # The sequence an AppendOnlyLog stands in for is a tuple, so it converts
    # exactly as the tuple field it replaced would have.
    return tuple(_convert(item) for item in value)


def _named(value: Any) -> Any:
    return type(value)(*(_convert(item) for item in value))


def _sequence(value: Any) -> Any:
    return type(value)(_convert(item) for item in value)


def _proxy(value: Any) -> Any:
    return {_convert(k): _convert(v) for k, v in value.items()}


def _mapping(value: Any) -> Any:
    return type(value)((_convert(k), _convert(v)) for k, v in value.items())


def _plan(cls: type) -> Any:
    """How a value of ``cls`` converts: decided once per class, in ``_convert``'s order.

    Every rule reads the value's class -- whether it declares a projection, is a
    dataclass, an ``AppendOnlyLog``, a list or tuple (and a named one), a
    ``MappingProxyType`` or a ``dict`` -- so the answer is the class's and is
    the same for each of its values. Deciding it once is the conversion it
    always was, without five type tests and a field-table walk per value (M11,
    the digest of a run being as dear as the run itself).
    """

    if issubclass(cls, type):
        # A class is converted as itself: no rule applies to a type.
        return _as_is
    if hasattr(cls, "__serializable__"):
        # Checked before the dataclass branch: a dataclass may declare a
        # projection precisely because its field shape is not serializable.
        return _project
    if is_dataclass(cls):
        names = tuple(f.name for f in fields(cls))

        def _dataclass(value: Any) -> Any:
            return {name: _convert(getattr(value, name)) for name in names}

        return _dataclass
    if issubclass(cls, AppendOnlyLog):
        return _log
    if issubclass(cls, list | tuple):
        # Preserve list/tuple identity (and namedtuple shape) as asdict does.
        return _named if hasattr(cls, "_fields") else _sequence
    if issubclass(cls, MappingProxyType):
        # Checked before ``dict``, which it is not a subclass of. A read-only
        # view converts as the mapping it is a view of; the proxy itself has no
        # JSON form and would otherwise reach the encoder and be refused.
        return _proxy
    if issubclass(cls, dict):
        return _mapping
    return _as_is


#: Each class's conversion, decided on first sight.
_PLANS: dict[type, Any] = {Instant: repr}


def _convert(value: Any) -> Any:
    """Recursively convert one value, mirroring ``dataclasses.asdict``."""

    cls = type(value)
    try:
        plan = _PLANS[cls]
    except KeyError:
        plan = _PLANS[cls] = _plan(cls)
    return plan(value)


def _plain_dataclass(cls: type) -> bool:
    """Whether ``cls`` converts by its fields: a dataclass declaring no projection."""

    return not issubclass(cls, type) and not hasattr(cls, "__serializable__") and is_dataclass(cls)


def _deferral(cls: type) -> Any:
    """How a value of ``cls`` converts for the deterministic encoder (v4.3, TD-115).

    As :func:`_plan` converts it, with two differences that leave the text the
    encoder writes unchanged:

    * an item of a list, tuple or log, or a mapping's value, that is a plain
      dataclass -- one converted by its fields -- is left as it is, for the
      encoder, whose hook converts it by :func:`encoder_dict` when it reaches
      it. A run's record is mostly such collections, so it is converted an item
      at a time as it is written, each conversion released once written,
      rather than whole before the first byte;
    * a ``Decimal`` converts to ``str(value)``, the text the hook would write for
      it, so the encoder writes it without calling the hook.

    Keys convert as :func:`_convert` converts them, since the encoder never
    hands a key to its hook.
    """

    if issubclass(cls, type):
        return _as_is
    if hasattr(cls, "__serializable__"):
        return lambda value: _convert_deferred(value.__serializable__())
    if issubclass(cls, Decimal):
        return str
    if is_dataclass(cls):
        names = tuple(f.name for f in fields(cls))
        _PLAIN[cls] = True
        return lambda value: {name: _convert_deferred(getattr(value, name)) for name in names}
    if issubclass(cls, AppendOnlyLog):
        return lambda value: tuple(
            [item if _PLAIN.get(type(item)) else _convert_deferred(item) for item in value]
        )
    if issubclass(cls, list | tuple):
        if hasattr(cls, "_fields"):
            return lambda value: type(value)(
                *[item if _PLAIN.get(type(item)) else _convert_deferred(item) for item in value]
            )
        return lambda value: type(value)(
            [item if _PLAIN.get(type(item)) else _convert_deferred(item) for item in value]
        )
    if issubclass(cls, MappingProxyType):
        return lambda value: {
            _convert(k): v if _PLAIN.get(type(v)) else _convert_deferred(v)
            for k, v in value.items()
        }
    if issubclass(cls, dict):
        return lambda value: type(value)(
            (_convert(k), v if _PLAIN.get(type(v)) else _convert_deferred(v))
            for k, v in value.items()
        )
    return _as_is


#: Each class's conversion for the encoder, decided on first sight.
_DEFERRALS: dict[type, Any] = {Instant: repr}
#: The plain dataclasses, marked as their conversion is first decided: an item
#: of a class not yet marked converts at once, which is the same text.
_PLAIN: dict[type, bool] = {}


def _convert_deferred(value: Any) -> Any:
    cls = type(value)
    try:
        deferral = _DEFERRALS[cls]
    except KeyError:
        deferral = _DEFERRALS[cls] = _deferral(cls)
    return deferral(value)


def encoder_dict(instance: object) -> dict[str, Any] | None:
    """A plain dataclass as the deterministic encoder converts it.

    The dict :func:`dataclass_to_dict` converts it to, except that an item of a
    list, tuple or log, or a mapping's value, that is a plain dataclass, at any
    depth, is left for the encoder, which converts it by this function when it
    reaches it, and a ``Decimal`` is its text (v4.3, TD-115). The JSON the
    encoder writes is the same text; only when each value is converted changes,
    so a run's record is never held converted whole.

    ``None`` for anything else -- a dataclass declaring a projection, a class, a
    value that is not a dataclass -- so the encoder's hook asks this first, at
    the cost of one lookup for a class it has seen.
    """

    cls = type(instance)
    plain = _PLAIN.get(cls)
    if plain is None:
        plain = _plain_dataclass(cls)
        if not plain:
            _PLAIN[cls] = False
    if not plain:
        return None
    converted: dict[str, Any] = _convert_deferred(instance)
    return converted


def to_serializable(value: object) -> Any:
    """Convert any value to its serializable form, projections included."""

    return _convert(value)


def dataclass_to_dict(instance: object) -> dict[str, Any]:
    """Serialize a dataclass instance to a dictionary."""

    if isinstance(instance, type) or not is_dataclass(instance):
        raise AlphaLabSerializationError("instance must be a dataclass instance")
    converted = _convert(instance)
    if not isinstance(converted, dict):
        raise AlphaLabSerializationError(
            f"{type(instance).__name__} projects to "
            f"{type(converted).__name__}, not a mapping; use to_serializable()"
        )
    return cast(dict[str, Any], converted)
