"""Values kept as JSON with the type of each, and read back as exactly what was written.

The shared encoder writes a ``Decimal`` as its text and a tuple as an array, and
a reader who is not told which it was cannot tell (ledger LIM-004). A *typed
form* tells it (v4.4, ADR-0093). What JSON reads back as itself is written as
itself: ``None``, a ``bool``, an ``int``, a finite ``float``, a ``str`` and a
``list``. Everything else is an object of one member, named for its type:

======================================  ============================================
A value of type                         Is written
======================================  ============================================
``Decimal``                             ``{"decimal": "2.50"}``, its exponent kept
``float``, infinite                     ``{"float": "-inf"}``
``UUID``                                ``{"uuid": "..."}``, its canonical text
``Instant``                             ``{"instant": "1700000000000000100ns"}``
``date``                                ``{"date": "2026-01-05"}``
``time``, ``datetime``                  ``{"time": ["09:30:00", zone, fold]}``
``timedelta``                           ``{"timedelta": [days, seconds, microseconds]}``
``timezone``                            ``{"timezone": [offset, name or null]}``
``ZoneInfo``                            ``{"zoneinfo": "America/New_York"}``
``tuple``                               ``{"tuple": [...]}``
``deque``                               ``{"deque": [[...], maxlen]}`` (v4.5)
``set``, ``frozenset``                  ``{"set": [...]}``, sorted by their texts
``dict``, a read-only view of one       ``{"dict": [[key, value], ...]}``, in order
an ``Enum`` member                      ``{"enum": ["Side", "BUY"]}``
a dataclass                             ``{"dataclass": ["Window", {"fast": 5}]}``
a named tuple                           ``{"namedtuple": ["Point", {"x": 1}]}``
======================================  ============================================

A mapping is written as its pairs, so none a caller holds is ever taken for a
type, its keys keep theirs, and it comes back in the order it had. Anything the
table does not name is refused, by where it is: nothing is coerced, and nothing
is left out.

One value has one text, and a reader refuses any other spelling of it; a member its
enum now keeps as another's alias still reads. A class is written by its name, and
read back as the class the reader was handed under that name: a name is never used
to import or to look anything up. A dataclass is rebuilt by its own constructor, so
its constraints hold on the way back, and is refused if it makes something else of
what it is given. What a value holds twice is written twice, and reads back as two.
"""

from __future__ import annotations

import json
import math
from collections import deque
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, fields, is_dataclass
from datetime import date, datetime, time, timedelta, timezone, tzinfo
from decimal import Decimal
from enum import Enum, Flag
from functools import reduce
from operator import or_
from types import MappingProxyType
from typing import Any, Final, NoReturn
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from alphalab.common.exceptions import AlphaLabValidationError
from alphalab.common.instant import Instant

__all__ = [
    "DEEPEST",
    "classes_by_name",
    "form_text",
    "named_classes",
    "same_typed",
    "typed_form",
    "typed_value",
]

#: How many containers may sit one within another. A form is read by recursion, and
#: a bound of its own refuses the same value on every host.
DEEPEST: Final = 100

#: The first whole number of more digits than an interpreter reads by default.
_TOO_WIDE: Final = 10**4300

_KEPT: Final = (
    "None, a bool, int, float, str, Decimal, UUID, Instant, date, time, datetime, timedelta, "
    "timezone or ZoneInfo, an enum member, a dataclass that is nothing else, a named tuple, and "
    "lists, tuples, deques, sets and dicts of them"
)


def _refuse(where: str, message: str) -> NoReturn:
    raise AlphaLabValidationError(f"{where}: {message}")


def _shown(value: Any) -> str:
    """``value`` as a message shows it: whole when it is short."""

    text = repr(value)
    return text if len(text) <= 80 else f"{text[:77]}..."


def form_text(form: Any) -> str:
    """The one text of ``form``.

    Raises:
        ValueError: If it holds a number JSON has none of.
    """

    return json.dumps(form, sort_keys=True, separators=(",", ":"), allow_nan=False)


# --------------------------------------------------------------------------- #
# The types that are written as their own text or parts
# --------------------------------------------------------------------------- #


def _write_number(value: Any) -> str:
    if math.isnan(value):
        raise ValueError("is not a number, and equals nothing, itself included")
    return str(value)


def _write_offset(value: timezone) -> list[Any]:
    offset, name = value.utcoffset(None), value.tzname(None)
    return [_write_span(offset), None if name == timezone(offset).tzname(None) else name]


def _read_offset(content: Any) -> timezone:
    span, name = content
    offset = _read_span(span)
    return timezone(offset) if name is None else timezone(offset, name)


def _write_span(value: timedelta) -> list[int]:
    return [value.days, value.seconds, value.microseconds]


def _read_span(content: Any) -> timedelta:
    days, seconds, microseconds = content
    return timedelta(days=days, seconds=seconds, microseconds=microseconds)


def _write_zone(value: ZoneInfo) -> str:
    if value.key is None:
        raise ValueError("is a ZoneInfo read from a file, with no name to find it by")
    return value.key


def _write_clock(value: time | datetime) -> list[Any]:
    zone = value.tzinfo
    form: Any = None
    if type(zone) is timezone:
        form = {"timezone": _write_offset(zone)}
    elif type(zone) is ZoneInfo:
        form = {"zoneinfo": _write_zone(zone)}
    elif zone is not None:
        raise ValueError(
            f"is in the zone of a {_class_name(type(zone))}; give it a datetime.timezone or a "
            "zoneinfo.ZoneInfo"
        )
    return [value.replace(tzinfo=None).isoformat(), form, value.fold]


def _read_zone(form: Any) -> tzinfo | None:
    if form is None:
        return None
    ((tag, content),) = form.items()
    readers: dict[str, Callable[[Any], tzinfo]] = {"timezone": _read_offset, "zoneinfo": ZoneInfo}
    return readers[tag](content)


def _read_time(content: Any) -> time:
    text, zone, fold = content
    return time.fromisoformat(text).replace(tzinfo=_read_zone(zone), fold=fold)


def _read_datetime(content: Any) -> datetime:
    text, zone, fold = content
    return datetime.fromisoformat(text).replace(tzinfo=_read_zone(zone), fold=fold)


@dataclass(frozen=True, slots=True)
class _Scalar:
    """A type written as its own text or parts, and read from nothing but them."""

    tag: str
    write: Callable[[Any], Any]
    read: Callable[[Any], Any]


_SCALARS: Final[Mapping[type, _Scalar]] = MappingProxyType(
    {
        # A finite float is written as itself, and never reaches this.
        float: _Scalar("float", _write_number, {"inf": math.inf, "-inf": -math.inf}.__getitem__),
        Decimal: _Scalar("decimal", _write_number, Decimal),
        UUID: _Scalar("uuid", str, UUID),
        Instant: _Scalar("instant", repr, Instant.parse),
        date: _Scalar("date", date.isoformat, date.fromisoformat),
        time: _Scalar("time", _write_clock, _read_time),
        datetime: _Scalar("datetime", _write_clock, _read_datetime),
        timedelta: _Scalar("timedelta", _write_span, _read_span),
        timezone: _Scalar("timezone", _write_offset, _read_offset),
        ZoneInfo: _Scalar("zoneinfo", _write_zone, ZoneInfo),
    }
)
_SCALAR_TAGS: Final = MappingProxyType({scalar.tag: scalar for scalar in _SCALARS.values()})

#: What reading a text or its parts raises when they are not a value's.
_UNREADABLE: Final = (ArithmeticError, AttributeError, LookupError, OSError, TypeError, ValueError)


# --------------------------------------------------------------------------- #
# The types a caller defines
# --------------------------------------------------------------------------- #


def _class_name(cls: type) -> str:
    return f"{cls.__module__}.{cls.__qualname__}"


#: What a dataclass may not also be: it would hold more than its fields say.
_CONTENTS: Final = (
    *(bool, int, float, complex, str, bytes, bytearray, Decimal, UUID),
    *(date, time, timedelta, tzinfo, list, tuple, deque, set, frozenset, dict),
)


def _tag(cls: Any) -> str | None:
    """What a class's values are written as, if it is one that a caller defines and hands back."""

    if not isinstance(cls, type):
        return None
    if issubclass(cls, Enum):
        return "enum"
    if is_dataclass(cls):
        return None if issubclass(cls, _CONTENTS) else "dataclass"
    if issubclass(cls, tuple) and hasattr(cls, "_fields"):
        return "namedtuple"
    return None


def _taken(cls: Any) -> dict[str, bool]:
    """A dataclass's or a named tuple's fields, and whether its constructor takes each."""

    if is_dataclass(cls):
        return {item.name: item.init for item in fields(cls)}
    return dict.fromkeys(cls._fields, True)


def classes_by_name(classes: Iterable[type]) -> dict[str, type]:
    """Each class by the name a form knows it by.

    Raises:
        AlphaLabValidationError: If one is no enum, dataclass or named tuple, or two
            share a name.
    """

    named: dict[str, type] = {}
    for cls in classes:
        if _tag(cls) is None:
            raise AlphaLabValidationError(
                f"{cls!r} is not an enum, a dataclass that is nothing else, or a named tuple: no "
                "other class is written by name."
            )
        if named.setdefault(cls.__qualname__, cls) is not cls:
            raise AlphaLabValidationError(
                f"{_class_name(named[cls.__qualname__])} and {_class_name(cls)} are two classes "
                "of one name, and a form would not say which."
            )
    return named


# --------------------------------------------------------------------------- #
# Writing
# --------------------------------------------------------------------------- #


class _Writer:
    """Writes values, and remembers each class only a caller can hand back."""

    __slots__ = ("_inside", "classes")

    def __init__(self) -> None:
        self.classes: dict[str, type] = {}
        #: The containers being written, the outermost first.
        self._inside: list[int] = []

    def write(self, value: Any, where: str) -> Any:
        kind = type(value)
        if value is None or kind is bool or kind is str:
            return value
        if kind is int:
            if not -_TOO_WIDE < value < _TOO_WIDE:
                _refuse(where, "is a whole number of more than 4,300 digits")
            return value
        if kind is float and math.isfinite(value):
            return value
        scalar = _SCALARS.get(kind)
        if scalar is not None:
            try:
                return {scalar.tag: scalar.write(value)}
            except ValueError as refused:
                _refuse(where, f"{_shown(value)} {refused}")
        if isinstance(value, Enum):
            return {"enum": [self._named(kind, where), *_member_names(value, where)]}
        if id(value) in self._inside:
            _refuse(where, f"holds itself, a {kind.__qualname__} that would never end")
        if len(self._inside) == DEEPEST:
            _refuse(where, f"is more than {DEEPEST} containers deep")
        self._inside.append(id(value))
        try:
            return self._contained(value, kind, where)
        finally:
            self._inside.pop()

    def _contained(self, value: Any, kind: type, where: str) -> Any:
        if kind is list or kind is tuple:
            items = [self.write(item, f"{where}[{index}]") for index, item in enumerate(value)]
            return items if kind is list else {"tuple": items}
        if kind is deque:
            items = [self.write(item, f"{where}[{index}]") for index, item in enumerate(value)]
            return {"deque": [items, value.maxlen]}
        if kind is set or kind is frozenset:
            members = [self.write(item, f"{where} member") for item in value]
            return {kind.__name__: sorted(members, key=form_text)}
        if kind is dict:
            return {"dict": self._pairs(value, where)}
        if kind is MappingProxyType:
            behind = type(value.copy())
            if behind is not dict:
                _refuse(where, f"is a read-only view of a {_class_name(behind)}, not of a dict")
            return {"mappingproxy": self._pairs(value, where)}
        tag = _tag(kind)
        if tag is None:
            _refuse(where, f"a {_class_name(kind)} is not kept with its type; what is: {_KEPT}")
        return {tag: [self._named(kind, where), self._fields(value, where)]}

    def _pairs(self, value: Mapping[Any, Any], where: str) -> list[Any]:
        return [
            [self.write(key, f"{where} key"), self.write(item, f"{where}[{_shown(key)}]")]
            for key, item in value.items()
        ]

    def _fields(self, value: Any, where: str) -> dict[str, Any]:
        # A field that is neither given nor compared is no part of a dataclass's
        # value: an index it keeps for itself.
        names = (
            [item.name for item in fields(value) if item.init or item.compare]
            if is_dataclass(value)
            else value._fields
        )
        written = {}
        for name in names:
            if not hasattr(value, name):
                _refuse(f"{where}.{name}", "was never set")
            written[name] = self.write(getattr(value, name), f"{where}.{name}")
        return written

    def _named(self, cls: type, where: str) -> str:
        name = cls.__qualname__
        held = self.classes.setdefault(name, cls)
        if held is not cls:
            _refuse(
                where,
                f"{_class_name(held)} and {_class_name(cls)} are two classes of one name, and "
                "what is written would not say which",
            )
        return name


def _member_names(value: Enum, where: str) -> list[str]:
    """An enum member's name; for a flag, the names of the members it combines, sorted.

    A flag's are its one-bit members, and any other that names a bit none of them
    does.
    """

    if not isinstance(value, Flag):
        return [value.name]
    cls = type(value)
    held = [item for item in cls.__members__.values() if item.value & value.value == item.value]
    single = {item.value for item in held if item.value.bit_count() == 1}
    named = reduce(or_, single, 0)
    names = {str(item.name) for item in held if item.value in single or item.value & ~named}
    if _combined(cls, names) != value:
        _refuse(where, f"{value!r} holds a bit no {cls.__qualname__} member names")
    return sorted(names)


def _combined(cls: Any, names: Iterable[str]) -> Any:
    return reduce(or_, (cls[name] for name in names), cls(0))


# --------------------------------------------------------------------------- #
# Reading
# --------------------------------------------------------------------------- #


class _Reader:
    """Reads forms, as the classes it was handed.

    Handed ``None`` it reads the form alone, for whoever has a payload and not yet
    the classes: what only a caller or a host can supply is named and not looked
    up, and what is returned is of no use.
    """

    __slots__ = ("_classes", "named")

    def __init__(self, classes: Mapping[str, type] | None) -> None:
        self._classes = classes
        #: Each class the form names, and what its values were written as.
        self.named: dict[str, str] = {}

    def read(self, form: Any, where: str, depth: int = 0) -> Any:
        if form is None or type(form) in (bool, int, float, str):
            return form
        if type(form) is list:
            return self._items(form, where, depth)
        if type(form) is not dict or len(form) != 1:
            _refuse(where, f"{_shown(form)} is not one value, named for its type")
        ((tag, content),) = form.items()
        scalar = _SCALAR_TAGS.get(tag)
        if scalar is not None:
            return self._scalar(scalar, content, where)
        match tag:
            case "enum":
                return self._enum(content, where)
            case "tuple":
                return tuple(self._items(content, where, depth))
            case "deque":
                return self._deque(content, where, depth)
            case "set" | "frozenset":
                return self._set(tag, content, where, depth)
            case "dict" | "mappingproxy":
                return self._mapping(tag, content, where, depth)
            case "dataclass" | "namedtuple":
                return self._record(tag, content, where, depth)
        _refuse(where, f"{_shown(tag)} names no type this release keeps")

    def _scalar(self, scalar: _Scalar, content: Any, where: str) -> Any:
        try:
            value = scalar.read(content)
            written = form_text(scalar.write(value))
        except ZoneInfoNotFoundError:
            if self._classes is None:
                return None
            _refuse(where, f"{_shown(content)} is in a time zone this host does not have")
        except _UNREADABLE:
            value, written = None, ""
        if written != form_text(content):
            one = f"{'an' if scalar.tag == 'instant' else 'a'} {scalar.tag}"
            _refuse(where, f"{_shown(content)} is not how {one} is written")
        return value

    def _items(self, content: Any, where: str, depth: int) -> list[Any]:
        if type(content) is not list:
            _refuse(where, f"expected a list of what it holds, found {_shown(content)}")
        if depth == DEEPEST:
            _refuse(where, f"is more than {DEEPEST} containers deep")
        return [
            self.read(item, f"{where}[{index}]", depth + 1) for index, item in enumerate(content)
        ]

    def _deque(self, content: Any, where: str, depth: int) -> Any:
        if type(content) is not list or len(content) != 2:
            _refuse(where, f"{_shown(content)} is not what a deque holds and the most it may")
        items, most = self._items(content[0], where, depth), content[1]
        if most is not None and (type(most) is not int or most < len(items)):
            _refuse(where, f"holds {len(items)} and may hold {_shown(most)}")
        return deque(items, most)

    def _set(self, tag: str, content: Any, where: str, depth: int) -> Any:
        members = self._items(content, where, depth)
        texts = [form_text(form) for form in content]
        if texts != sorted(set(texts)):
            _refuse(where, "a set's members are written once each, sorted by their texts")
        if self._classes is None:
            return None
        made = _hashed(frozenset if tag == "frozenset" else set, members, where)
        if len(made) != len(members):
            _refuse(where, "holds two members that are equal")
        return made

    def _mapping(self, tag: str, content: Any, where: str, depth: int) -> Any:
        if type(content) is not list or any(
            type(pair) is not list or len(pair) != 2 for pair in content
        ):
            _refuse(where, f"expected pairs of a key and its value, found {_shown(content)}")
        keys = self._items([key for key, _ in content], f"{where} key", depth)
        items = [
            self.read(form, f"{where}[{_shown(key)}]", depth + 1)
            for key, (_, form) in zip(keys, content, strict=True)
        ]
        if self._classes is None:
            return None
        made = _hashed(dict, zip(keys, items, strict=True), where)
        if len(made) != len(keys):
            _refuse(where, "holds two keys that are equal")
        return made if tag == "dict" else MappingProxyType(made)

    def _enum(self, content: Any, where: str) -> Any:
        if (
            type(content) is not list
            or not content
            or any(type(name) is not str for name in content)
        ):
            _refuse(where, f"{_shown(content)} is not an enum's name and its member's")
        name, *members = content
        if members != sorted(set(members)):
            _refuse(where, f"names {name}'s members twice or out of their order")
        cls: Any = self._class(name, "enum", where)
        if cls is None:
            return None
        absent = next((member for member in members if member not in cls.__members__), None)
        if absent is not None:
            _refuse(where, f"{name} has no member {absent!r}")
        if not issubclass(cls, Flag):
            if len(members) != 1:
                _refuse(where, f"names {len(members)} members of {name}, which combines none")
            return cls[members[0]]
        return _combined(cls, members)

    def _record(self, tag: str, content: Any, where: str, depth: int) -> Any:
        if not (
            type(content) is list
            and len(content) == 2
            and type(content[0]) is str
            and type(content[1]) is dict
        ):
            _refuse(where, f"{_shown(content)} is not a class's name and its fields")
        if depth == DEEPEST:
            _refuse(where, f"is more than {DEEPEST} containers deep")
        name, forms = content
        cls: Any = self._class(name, tag, where)
        held = {
            field: self.read(form, f"{where}.{field}", depth + 1) for field, form in forms.items()
        }
        if cls is None:
            return None
        taken = _taken(cls)
        unknown = next((field for field in held if field not in taken), None)
        if unknown is not None:
            _refuse(where, f"{name} has no field {unknown!r}")
        try:
            made = cls(**{field: value for field, value in held.items() if taken[field]})
        except Exception as refused:  # the class's own constraints, or a field it now needs
            raise AlphaLabValidationError(
                f"{where}: {name} refused what was recorded: {refused}"
            ) from refused
        for field, value in held.items():
            kept = getattr(made, field, None)
            if not same_typed(kept, value):
                _refuse(
                    f"{where}.{field}",
                    f"{name} makes {_shown(kept)} of the {_shown(value)} it is given",
                )
        return made

    def _class(self, name: str, tag: str, where: str) -> type | None:
        if self.named.setdefault(name, tag) != tag:
            _refuse(where, f"{name} is written as {self.named[name]} and as {tag}")
        if self._classes is None:
            return None
        cls = self._classes.get(name)
        if cls is None:
            _refuse(where, f"is of the class {name}, which was not supplied")
        if _tag(cls) != tag:
            _refuse(where, f"{name} is written as {tag}, and the class supplied is {_tag(cls)}")
        return cls


def _hashed(make: Callable[[Any], Any], content: Any, where: str) -> Any:
    try:
        return make(content)
    except TypeError as unhashable:
        raise AlphaLabValidationError(
            f"{where}: holds what cannot be a member or a key: {unhashable}"
        ) from unhashable


# --------------------------------------------------------------------------- #
# What a caller asks for
# --------------------------------------------------------------------------- #


def typed_form(value: Any, where: str = "value") -> tuple[Any, tuple[type, ...]]:
    """``value`` as its typed form, and the classes it takes to read it back.

    Raises:
        AlphaLabValidationError: Naming the first part of ``value`` that has none.
    """

    writer = _Writer()
    form = writer.write(value, where)
    return form, tuple(writer.classes.values())


def named_classes(form: Any, where: str = "value") -> tuple[str, ...]:
    """The name of each class ``form`` needs, once it is known to be a typed form.

    Raises:
        AlphaLabValidationError: Naming the first part of ``form`` that is not one.
    """

    _require_json(form, where)
    reader = _Reader(None)
    reader.read(form, where)
    return tuple(reader.named)


def typed_value(form: Any, classes: Iterable[type], where: str = "value") -> Any:
    """The value ``form`` was written from, each class it names taken from ``classes``.

    Raises:
        AlphaLabValidationError: If ``form`` is not a typed form, names a class
            that was not supplied, or holds what its class refuses or changes.
    """

    _require_json(form, where)
    return _Reader(classes_by_name(classes)).read(form, where)


def _require_json(form: Any, where: str) -> None:
    """A number that is not one is no part of a form, and neither is what JSON cannot say."""

    try:
        form_text(form)
    except (RecursionError, TypeError, ValueError) as refused:
        raise AlphaLabValidationError(f"{where}: is not JSON: {refused}") from refused


def same_typed(left: Any, right: Any) -> bool:
    """Whether two values are equal, and of the same types at every depth.

    ``False`` when either has no typed form.
    """

    try:
        return form_text(typed_form(left)[0]) == form_text(typed_form(right)[0])
    except AlphaLabValidationError:
        return False
