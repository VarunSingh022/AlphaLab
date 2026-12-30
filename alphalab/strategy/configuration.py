"""A strategy's configuration, declared by type and read back exactly (ledger FUT-002).

What a strategy is configured with is recorded on its run's snapshot as the
encoder writes it, and read back as JSON reads it (LIM-004): a ``Decimal`` as
its text, a tuple as a list, an enum by its value or name, a dataclass as a
mapping. That conversion is exact and stated
(``tests/regression/test_strategy_configuration_contract.py``), and it is also
lossy in type -- ``restore(capture(s)) == s`` does not hold for such a value.

A strategy that declares its configuration's type closes that, without moving
the payload. It sets ``configuration_type`` on its class::

    @dataclass(frozen=True)
    class Bands:
        window: int
        width: Decimal
        sides: tuple[Side, ...] = (Side.BUY, Side.SELL)


    class MeanReversion(BaseStrategy):
        configuration_type = Bands

Then :meth:`~alphalab.strategy.supervisor.RuntimeSupervisor.configure` refuses a
value that is not of that type -- naming the field and what was found -- and
:func:`~alphalab.runtime.snapshot.restore` reads the recorded value back *as*
that type: the ``Decimal`` from its text, the tuple, the enum member, the
dataclass rebuilt through its own constructor, so its defaults and its
``__post_init__`` constraints hold on the way back too. The payload is what the
encoder has always written, so no schema moves and no run's ``result_id`` or
``configuration_id`` moves; a strategy that declares nothing is read back as
before.

What may be declared
--------------------
``None``, ``bool``, ``int``, ``float`` (finite), ``str``, ``Decimal`` (finite),
``UUID``, and since v4.4 an ``Instant``, a ``date`` and a ``time`` of no zone; an
``Enum`` subclass (a ``StrEnum`` or ``IntEnum`` written by value, a plain ``Enum``
by ``Class.MEMBER``); ``Literal`` of those; ``list[T]``, ``tuple[T, ...]`` and
``tuple[A, B, ...]``; ``dict[K, V]`` and ``Mapping[K, V]`` with ``K`` one of
``str``, ``int``, ``bool``, ``float``, ``Instant`` or a string or integer enum --
what JSON can key by; ``T | None``; ``Annotated[T, ...]``; a dataclass whose fields
are declared with such types; and ``Any``, for a value that is JSON-native already
(``None``, ``bool``, ``int``, ``str``, a finite ``float``, and lists and
string-keyed mappings of them), which reads back exact without a type. Anything
else -- a ``set``, a ``datetime``, a union of two non-``None`` types (its JSON form
would not say which), a class that is not a dataclass -- is refused when the
strategy is configured, never coerced.

A dataclass that writes itself in a form of its own (``__serializable__``), as a
``TimeFrame`` is written ``"1h"``, is read by the inverse it declares,
``__from_serializable__``. Until v4.4 a run with such a setting could be saved and not
restored (V44-F76). One that declares no inverse is admitted, as it always was, and is
refused on restore unless it wrote its own fields. One that declares both answers for a
field no declaration above covers -- an instrument's economics hold any class that says
what a contract is worth -- and a value of it is admitted when the class reads back what
it writes (v4.5).

Checks are strict: an ``int`` is not a ``float``, a ``bool`` not an ``int``, a
``str`` subclass not a ``str``, because each would read back as the other type.

A configuration nobody declared
-------------------------------
A declaration is its author's, and lists every type. A strategy whose settings are
its user's to choose has none to write, and one somebody else wrote may lack it.
Whoever configures such a strategy keeps the types by saying so (v4.4, LIM-004,
ADR-0093)::

    start_strategy(
        runtime,
        "MEAN",
        strategy,
        config=TypedConfiguration.of({"width": Decimal("2.50"), "windows": (5, 20)}),
        subscriptions={"bars"},
        at=start,
    )

The run then records the type of every value beside it, and a restore gives back a
:class:`TypedConfiguration` whose :attr:`~TypedConfiguration.value` is what was
given: sets, dates and what a declaration refuses among them. That is another
payload and another configuration, so such a run has a ``configuration_id`` and a
``result_id`` of its own; every other run keeps the ones it had. An author who
wants every user of a strategy to say so declares ``configuration_type =
TypedConfiguration``.
"""

from __future__ import annotations

import json
import math
import types
import typing
from collections.abc import Callable, Generator, Iterable, Mapping
from contextlib import contextmanager
from dataclasses import MISSING, dataclass, field, fields, is_dataclass
from datetime import date, time
from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import Any, Final, Literal, Union, get_args, get_origin
from uuid import UUID

from alphalab.common.exceptions import AlphaLabValidationError
from alphalab.common.instant import Instant
from alphalab.common.serialization import to_serializable
from alphalab.common.typed_form import (
    classes_by_name,
    form_text,
    named_classes,
    typed_form,
    typed_value,
)
from alphalab.strategy.exceptions import StrategyValidationError

__all__ = [
    "CONFIGURATION_ATTRIBUTE",
    "TYPED_CONFIGURATION_SCHEMA",
    "StrategyConfigurationError",
    "TypedConfiguration",
    "declared_configuration",
    "decode_configuration",
    "require_configuration",
]

#: The class attribute a strategy declares its configuration's type by.
CONFIGURATION_ATTRIBUTE: Final = "configuration_type"

#: The version of the form a :class:`TypedConfiguration` is recorded in.
TYPED_CONFIGURATION_SCHEMA: Final = 1

_NONE_TYPE: Final = type(None)
#: The types the encoder writes as one text, and what writes and reads it. A ``time``
#: is written without its zone or fold, so only one with neither is of its type here.
_TEXTS: Final[Mapping[type, tuple[Callable[[Any], str], Callable[[str], Any]]]] = (
    types.MappingProxyType(
        {
            Instant: (repr, Instant.parse),
            date: (date.isoformat, date.fromisoformat),
            time: (time.isoformat, time.fromisoformat),
        }
    )
)
_SCALARS: Final = (bool, int, float, str, Decimal, UUID, *_TEXTS)
_KEY_SCALARS: Final = (str, int, bool, float, Instant)


class StrategyConfigurationError(StrategyValidationError):
    """A configuration that would not read back as itself, or a type that cannot be declared."""


@dataclass(frozen=True, slots=True)
class TypedConfiguration:
    """A strategy's settings, kept with the type of every value in them (v4.4, ADR-0093).

    Made by :meth:`of` from the settings and given to a strategy in their place. What
    it keeps is their typed form (:mod:`alphalab.common.typed_form`), read back once
    before it is accepted, so nothing done later to the value it was made from
    changes it. Two are equal when their texts are: the same settings, of the same
    types, their mappings in the same order.

    Attributes:
        text: The version and the typed form, as the one JSON text they have.
        classes: The enums, dataclasses and named tuples :attr:`value` is rebuilt
            with. They are the program's and are never recorded: a configuration
            read from a payload knows them by name until :meth:`resolved` is given
            them.
    """

    text: str
    classes: tuple[type, ...] = field(default=(), repr=False, compare=False)

    def __post_init__(self) -> None:
        payload = _json(self.text)
        if type(payload) is not dict or set(payload) != {"value", "version"}:
            raise _refuse("config", "a typed configuration states its version and its value")
        version = payload["version"]
        if type(version) is not int or version != TYPED_CONFIGURATION_SCHEMA:
            raise _refuse(
                "config",
                f"a typed configuration of version {version!r}; this release reads version "
                f"{TYPED_CONFIGURATION_SCHEMA}",
            )
        with _as_configuration():
            named_classes(payload["value"], "config")
        if form_text(payload) != self.text:
            raise _refuse("config", "is not the one text of the typed configuration it states")

    @classmethod
    def of(cls, value: Any) -> TypedConfiguration:
        """``value``'s, once it is known to read back as itself.

        Raises:
            StrategyConfigurationError: Naming the first part of ``value`` that has
                no typed form, or that its own class does not rebuild.
        """

        if isinstance(value, TypedConfiguration):
            raise _refuse("config", "is a TypedConfiguration already")
        with _as_configuration():
            form, classes = typed_form(value, "config")
        made = cls(form_text({"value": form, "version": TYPED_CONFIGURATION_SCHEMA}), classes)
        made._read()
        return made

    @classmethod
    def from_primitives(cls, payload: Any) -> TypedConfiguration:
        """The one a payload records, its classes not yet known.

        Raises:
            StrategyConfigurationError: If ``payload`` is not what a typed
                configuration is recorded as, or is of a version this release does
                not read.
        """

        try:
            return cls(form_text(payload))
        except (RecursionError, TypeError, ValueError) as refused:
            raise _refuse("config", f"is not JSON: {refused}") from refused

    @property
    def names(self) -> tuple[str, ...]:
        """The name of each class these settings need, in the order they are met."""

        return named_classes(_json(self.text)["value"])

    @property
    def value(self) -> Any:
        """The settings: equal to what was given and of its types, and a copy of its own each time.

        Raises:
            StrategyConfigurationError: If a class they need is not among
                :attr:`classes`.
        """

        return self._read()

    def resolved(self, classes: Iterable[type]) -> TypedConfiguration:
        """These settings, able to give their value: each class they need is in ``classes``.

        Raises:
            StrategyConfigurationError: Naming each class they need that is not, or
                the first part of them its class refuses or changes.
        """

        with _as_configuration():
            known = classes_by_name(self.classes) | classes_by_name(classes)
        missing = [name for name in self.names if name not in known]
        if missing:
            raise _refuse(
                "config", f"needs the class {', '.join(missing)}, and none of that name was given"
            )
        resolved = TypedConfiguration(self.text, tuple(known[name] for name in self.names))
        resolved._read()
        return resolved

    def __serializable__(self) -> Any:
        """What a payload records: the version and the typed form."""

        return _json(self.text)

    def _read(self) -> Any:
        with _as_configuration():
            return typed_value(_json(self.text)["value"], self.classes, "config")


@contextmanager
def _as_configuration() -> Generator[None]:
    """What a typed form refuses within, refused as a configuration."""

    try:
        yield
    except AlphaLabValidationError as refused:
        raise StrategyConfigurationError(str(refused)) from refused


def _json(text: Any) -> Any:
    try:
        return json.loads(text)
    except (RecursionError, TypeError, ValueError) as refused:
        raise _refuse("config", f"is not JSON text: {refused}") from refused


def declared_configuration(instance: object) -> Any | None:
    """The type ``instance``'s class declares its configuration as, or ``None``."""

    return getattr(type(instance), CONFIGURATION_ATTRIBUTE, None)


def require_configuration(value: Any, declared: Any, where: str = "config") -> None:
    """Refuse ``value`` unless it is of the ``declared`` type, exactly enough to read back as it.

    A class that declares :class:`TypedConfiguration` is configured with one, and
    one that declares any other type with a value of it. A dataclass that makes
    something else of what it is given is admitted, as it always was, and refused
    when what is recorded of it is restored (:func:`decode_configuration`).

    Raises:
        StrategyConfigurationError: Naming the first field that is not, or the
            first part of ``declared`` that cannot be declared.
    """

    if declared is TypedConfiguration:
        if type(value) is not TypedConfiguration:
            raise _refuse(
                where,
                f"expected a TypedConfiguration, found {_found(value)}: TypedConfiguration.of "
                "keeps the type of every setting it is given",
            )
        return
    _require_declarable(declared, where, set())
    if type(value) is TypedConfiguration:
        raise _refuse(
            where,
            "is a TypedConfiguration, and the class declares the type of its configuration, "
            "which reads back exactly without one: give it the value itself",
        )
    _require(value, declared, where)


def decode_configuration(
    value: Any, declared: Any, where: str = "config", *, recorded: bool = False
) -> Any:
    """Read the encoder's form of a configuration back as its ``declared`` type.

    The inverse of what the encoder writes for a value :func:`require_configuration`
    admits: ``decode(json(encode(v))) == v``, and of the same types. A dataclass
    that makes something else of what it is given -- basis points held as a
    fraction -- has no such inverse, since what was written is what it holds.

    Args:
        value: The encoder's form of a configuration.
        declared: Its type.
        where: What a refusal names.
        recorded: Whether ``value`` was written of a configuration, not composed as
            what one is made from. A dataclass that changes it is then refused:
            until v4.4 a restore read it back as another value (V44-F47).

    Raises:
        StrategyConfigurationError: If ``value`` is not the encoder's form of a
            value of that type, naming the field.
    """

    if declared is TypedConfiguration:
        return TypedConfiguration.from_primitives(value)
    _require_declarable(declared, where, set())
    decoded = _decode(value, declared, where, recorded)
    if recorded:
        _require(decoded, declared, where)
    return decoded


# --------------------------------------------------------------------------- #
# The type, on its own
# --------------------------------------------------------------------------- #


def _unwrap(declared: Any) -> Any:
    """``declared`` without ``Annotated`` metadata."""

    while get_origin(declared) is typing.Annotated:
        declared = get_args(declared)[0]
    return declared


def _optional(declared: Any) -> Any | None:
    """``T`` for ``T | None`` (or ``Optional[T]``), else ``None``."""

    if get_origin(declared) in (Union, types.UnionType):
        members = [member for member in get_args(declared) if member is not _NONE_TYPE]
        if len(members) == 1 and len(get_args(declared)) == 2:
            return members[0]
    return None


def _refuse(where: str, message: str) -> StrategyConfigurationError:
    return StrategyConfigurationError(f"{where}: {message}")


def _enum_spelling(cls: type[Enum]) -> str:
    """How the encoder writes a member of ``cls``: ``value`` or ``name``."""

    if issubclass(cls, str | int):
        return "value"
    return "name"


def _require_declarable(declared: Any, where: str, seen: set[int]) -> None:
    declared = _unwrap(declared)
    if declared is Any or declared is None or declared is _NONE_TYPE:
        return
    inner = _optional(declared)
    if inner is not None:
        _require_declarable(inner, where, seen)
        return
    origin = get_origin(declared)
    if origin in (Union, types.UnionType):
        raise _refuse(
            where,
            f"{declared} is a union of two types besides None; its recorded form would not "
            "say which, so it cannot be read back. Declare one type.",
        )
    if origin is Literal:
        for member in get_args(declared):
            if type(member) not in (bool, int, str):
                raise _refuse(where, f"Literal member {member!r} is not a bool, int or str.")
        return
    if origin is list:
        (item,) = get_args(declared) or (Any,)
        _require_declarable(item, f"{where}[]", seen)
        return
    if origin is tuple:
        args = get_args(declared)
        if len(args) == 2 and args[1] is Ellipsis:
            _require_declarable(args[0], f"{where}[]", seen)
        else:
            for index, item in enumerate(args):
                _require_declarable(item, f"{where}[{index}]", seen)
        return
    if origin in (dict, Mapping):
        key, item = get_args(declared) or (str, Any)
        key = _unwrap(key)
        if not (
            key in _KEY_SCALARS
            or (isinstance(key, type) and issubclass(key, Enum) and issubclass(key, str | int))
        ):
            raise _refuse(
                where,
                f"a mapping keyed by {key} cannot be recorded: JSON keys a mapping by "
                "str, int, bool, float, Instant or a string or integer enum.",
            )
        _require_declarable(item, f"{where}[]", seen)
        return
    if isinstance(declared, type):
        if declared in _SCALARS:
            return
        if issubclass(declared, Enum):
            if _enum_spelling(declared) == "name":
                for member in declared:
                    if str(member) != f"{declared.__name__}.{member.name}":
                        raise _refuse(
                            where,
                            f"{declared.__name__} redefines how its members print, so the "
                            "name it is recorded by cannot be read back.",
                        )
            return
        if is_dataclass(declared):
            if id(declared) in seen:
                return
            seen.add(id(declared))
            hints = typing.get_type_hints(declared, include_extras=True)
            for item in fields(declared):
                if not item.init:
                    raise _refuse(
                        f"{where}.{item.name}",
                        f"{declared.__name__}.{item.name} is not an __init__ field, so the "
                        "dataclass cannot be rebuilt from its recorded fields.",
                    )
                if _reads_itself(declared):
                    # A copy: a type refused here is refused again wherever else it is.
                    if _is_declarable(hints[item.name], set(seen)):
                        _require_declarable(hints[item.name], f"{where}.{item.name}", seen)
                    continue
                _require_declarable(hints[item.name], f"{where}.{item.name}", seen)
            return
    raise _refuse(
        where,
        f"{declared!r} cannot be declared: the recorded form of its values cannot be read "
        "back as them. See alphalab.strategy.configuration for what can.",
    )


def _reads_itself(declared: type) -> bool:
    """Whether a class writes a form of its own and declares its inverse."""

    return hasattr(declared, "__serializable__") and hasattr(declared, "__from_serializable__")


def _is_declarable(declared: Any, seen: set[int]) -> bool:
    try:
        _require_declarable(declared, "", seen)
    except StrategyConfigurationError:
        return False
    return True


# --------------------------------------------------------------------------- #
# A value against its type
# --------------------------------------------------------------------------- #


def _found(value: Any) -> str:
    return f"{type(value).__name__} {value!r}"


def _require(value: Any, declared: Any, where: str) -> None:
    declared = _unwrap(declared)
    if declared is Any:
        _require_native(value, where)
        return
    if declared is None or declared is _NONE_TYPE:
        if value is not None:
            raise _refuse(where, f"expected None, found {_found(value)}")
        return
    inner = _optional(declared)
    if inner is not None:
        if value is not None:
            _require(value, inner, where)
        return
    origin = get_origin(declared)
    if origin is Literal:
        allowed = get_args(declared)
        if not any(type(value) is type(member) and value == member for member in allowed):
            raise _refuse(where, f"expected one of {allowed!r}, found {_found(value)}")
        return
    if origin is list:
        if type(value) is not list:
            raise _refuse(where, f"expected a list, found {_found(value)}")
        (item,) = get_args(declared) or (Any,)
        for index, entry in enumerate(value):
            _require(entry, item, f"{where}[{index}]")
        return
    if origin is tuple:
        if type(value) is not tuple:
            raise _refuse(where, f"expected a tuple, found {_found(value)}")
        args = get_args(declared)
        if len(args) == 2 and args[1] is Ellipsis:
            for index, entry in enumerate(value):
                _require(entry, args[0], f"{where}[{index}]")
            return
        if len(value) != len(args):
            raise _refuse(where, f"expected {len(args)} items, found {len(value)}")
        for index, (entry, item) in enumerate(zip(value, args, strict=True)):
            _require(entry, item, f"{where}[{index}]")
        return
    if origin in (dict, Mapping):
        if origin is dict and type(value) is not dict:
            raise _refuse(where, f"expected a dict, found {_found(value)}")
        if not isinstance(value, Mapping):
            raise _refuse(where, f"expected a mapping, found {_found(value)}")
        key, item = get_args(declared) or (str, Any)
        for entry_key, entry in value.items():
            _require(entry_key, key, f"{where} key")
            _require(entry, item, f"{where}[{entry_key!r}]")
        return
    if isinstance(declared, type) and is_dataclass(declared):
        if type(value) is not declared:
            raise _refuse(where, f"expected a {declared.__name__}, found {_found(value)}")
        hints = typing.get_type_hints(declared, include_extras=True)
        answers = _reads_itself(declared)
        for item in fields(declared):
            if answers and not _is_declarable(hints[item.name], {id(declared)}):
                if getattr(value, item.name) is not None:
                    _require_read_back(value, declared, f"{where}.{item.name}")
                continue
            _require(getattr(value, item.name), hints[item.name], f"{where}.{item.name}")
        return
    if isinstance(declared, type) and issubclass(declared, Enum):
        if type(value) is not declared:
            raise _refuse(where, f"expected a {declared.__name__} member, found {_found(value)}")
        return
    if type(value) is not declared:
        raise _refuse(where, f"expected {declared.__name__}, found {_found(value)}")
    if (declared is float and not math.isfinite(value)) or (
        declared is Decimal and not value.is_finite()
    ):
        raise _refuse(where, f"{value!r} is not finite, and has no recorded form")
    if declared is time and (value.tzinfo is not None or value.fold):
        raise _refuse(where, f"{value!r} has a zone or a fold, which its recorded text would drop")


def _require_read_back(value: Any, declared: type, where: str) -> None:
    """``value`` is one its class gives back from what it writes (v4.5)."""

    read: Callable[[Any], Any] = declared.__from_serializable__  # type: ignore[attr-defined]
    try:
        made = read(json.loads(_recorded_text(value)))
    except Exception as refused:
        raise _refuse(
            where, f"{declared.__name__} cannot give back what it holds here: {refused}"
        ) from refused
    if made != value:
        raise _refuse(where, f"{declared.__name__} gives back {made!r}, and holds {value!r}")


def _require_native(value: Any, where: str) -> None:
    """A value declared ``Any`` must be one JSON reads back exactly."""

    if value is None or type(value) in (bool, int, str):
        return
    if type(value) is float:
        if not math.isfinite(value):
            raise _refuse(where, f"{value!r} is not finite, and has no recorded form")
        return
    if type(value) is list:
        for index, entry in enumerate(value):
            _require_native(entry, f"{where}[{index}]")
        return
    if type(value) is dict:
        for key, entry in value.items():
            if type(key) is not str:
                raise _refuse(where, f"a key {_found(key)} reads back as text; declare its type")
            _require_native(entry, f"{where}[{key!r}]")
        return
    raise _refuse(
        where,
        f"{_found(value)} is declared Any, and reads back as JSON reads it; declare its type",
    )


# --------------------------------------------------------------------------- #
# The recorded form back to the value
# --------------------------------------------------------------------------- #


def _decode(value: Any, declared: Any, where: str, recorded: bool) -> Any:
    declared = _unwrap(declared)
    if declared is Any:
        return value
    if declared is None or declared is _NONE_TYPE:
        if value is not None:
            raise _refuse(where, f"expected null, found {_found(value)}")
        return None
    inner = _optional(declared)
    if inner is not None:
        return None if value is None else _decode(value, inner, where, recorded)
    origin = get_origin(declared)
    if origin is Literal:
        for member in get_args(declared):
            if type(value) is type(member) and value == member:
                return member
        raise _refuse(where, f"expected one of {get_args(declared)!r}, found {_found(value)}")
    if origin in (list, tuple):
        if type(value) is not list:
            raise _refuse(where, f"expected a list, found {_found(value)}")
        args = get_args(declared)
        if origin is list:
            (item,) = args or (Any,)
            return [
                _decode(entry, item, f"{where}[{index}]", recorded)
                for index, entry in enumerate(value)
            ]
        if len(args) == 2 and args[1] is Ellipsis:
            return tuple(
                _decode(entry, args[0], f"{where}[{index}]", recorded)
                for index, entry in enumerate(value)
            )
        if len(value) != len(args):
            raise _refuse(where, f"expected {len(args)} items, found {len(value)}")
        return tuple(
            _decode(entry, item, f"{where}[{index}]", recorded)
            for index, (entry, item) in enumerate(zip(value, args, strict=True))
        )
    if origin in (dict, Mapping):
        if type(value) is not dict:
            raise _refuse(where, f"expected an object, found {_found(value)}")
        key, item = get_args(declared) or (str, Any)
        decoded = {
            _decode_key(entry_key, key, f"{where} key"): _decode(
                entry, item, f"{where}[{entry_key!r}]", recorded
            )
            for entry_key, entry in value.items()
        }
        return decoded if origin is dict else types.MappingProxyType(decoded)
    if isinstance(declared, type) and is_dataclass(declared):
        return _decode_dataclass(value, declared, where, recorded)
    if isinstance(declared, type) and issubclass(declared, Enum):
        return _decode_enum(value, declared, where)
    return _decode_scalar(value, declared, where)


def _decode_dataclass(value: Any, declared: type, where: str, recorded: bool) -> Any:
    names = {item.name for item in fields(declared)}
    read = getattr(declared, "__from_serializable__", None)
    # What was recorded is what the class wrote. What a caller composes may name its fields.
    if read is not None and (recorded or type(value) is not dict or not names.issuperset(value)):
        return _decode_own_form(value, declared, read, where, recorded)
    if type(value) is not dict:
        raise _refuse(
            where,
            f"expected an object of {declared.__name__}, found {_found(value)}{_unread(declared)}",
        )
    hints = typing.get_type_hints(declared, include_extras=True)
    unknown = sorted(set(value) - names)
    if unknown:
        raise _refuse(where, f"{declared.__name__} has no field {unknown[0]!r}{_unread(declared)}")
    arguments: dict[str, Any] = {}
    for item in fields(declared):
        if item.name in value:
            arguments[item.name] = _decode(
                value[item.name], hints[item.name], f"{where}.{item.name}", recorded
            )
        elif item.default is MISSING and item.default_factory is MISSING:
            raise _refuse(
                f"{where}.{item.name}", f"missing, and {declared.__name__} has no default"
            )
        # Absent with a default: the dataclass supplies it -- a field added since
        # the payload was written reads back at its declared default.
    try:
        made = declared(**arguments)
    except StrategyConfigurationError:
        raise
    except Exception as refused:  # the dataclass's own constraints refused it
        raise _refuse(
            where, f"{declared.__name__} refused the recorded value: {refused}"
        ) from refused
    if recorded:
        for name, given in arguments.items():
            kept = getattr(made, name)
            if _recorded_text(kept) != _recorded_text(given):
                raise _refuse(
                    f"{where}.{name}",
                    f"{declared.__name__} makes {kept!r} of the {given!r} recorded, so what was "
                    "configured cannot be rebuilt from it",
                )
    return made


def _decode_own_form(
    value: Any, declared: type, read: Callable[[Any], Any], where: str, recorded: bool
) -> Any:
    """What ``declared.__serializable__`` wrote, read by the inverse the class declares."""

    try:
        made = read(value)
    except Exception as refused:  # the class's own constraints refused it
        raise _refuse(
            where, f"{declared.__name__} refused the recorded value: {refused}"
        ) from refused
    _require(made, declared, where)
    if recorded and _recorded_text(made) != _recorded_text(value):
        raise _refuse(
            where,
            f"{declared.__name__} makes {made!r} of the {value!r} recorded, so what was "
            "configured cannot be rebuilt from it",
        )
    return made


def _unread(declared: type) -> str:
    """What a refusal says further of a class that writes itself and cannot read itself."""

    if not hasattr(declared, "__serializable__"):
        return ""
    return (
        f": {declared.__name__} declares __serializable__ and no __from_serializable__, so only "
        "its own fields can be read back"
    )


def _recorded_text(value: Any) -> str:
    """What the encoder writes for a value of a declared type: no mapping's order is in it."""

    return json.dumps(to_serializable(value), sort_keys=True, default=str)


def _decode_enum(value: Any, declared: type[Enum], where: str) -> Enum:
    try:
        if _enum_spelling(declared) == "value":
            if isinstance(value, bool) or not isinstance(value, str | int):
                raise ValueError(value)
            return declared(value)
        prefix = f"{declared.__name__}."
        if not isinstance(value, str) or not value.startswith(prefix):
            raise ValueError(value)
        return declared[value.removeprefix(prefix)]
    except (ValueError, KeyError) as refused:
        raise _refuse(where, f"{_found(value)} is not a {declared.__name__} member") from refused


def _decode_scalar(value: Any, declared: type, where: str) -> Any:
    if declared is bool or declared is str:
        if type(value) is not declared:
            raise _refuse(where, f"expected {declared.__name__}, found {_found(value)}")
        return value
    if declared is int:
        if type(value) is not int:
            raise _refuse(where, f"expected int, found {_found(value)}")
        return value
    if declared is float:
        if type(value) is not float:
            raise _refuse(where, f"expected float, found {_found(value)}")
        return value
    if declared is Decimal:
        if type(value) is not str:
            raise _refuse(where, f"expected a Decimal's text, found {_found(value)}")
        try:
            decoded = Decimal(value)
        except InvalidOperation as refused:
            raise _refuse(where, f"{value!r} is not a Decimal") from refused
        if not decoded.is_finite() or str(decoded) != value:
            raise _refuse(where, f"{value!r} is not the text of a finite Decimal")
        return decoded
    if declared is UUID:
        if type(value) is not str:
            raise _refuse(where, f"expected a UUID's text, found {_found(value)}")
        try:
            decoded_id = UUID(value)
        except ValueError as refused:
            raise _refuse(where, f"{value!r} is not a UUID") from refused
        if str(decoded_id) != value:
            raise _refuse(where, f"{value!r} is not a UUID's canonical text")
        return decoded_id
    if declared in _TEXTS:
        return _decode_text(value, declared, where)
    raise _refuse(where, f"{declared!r} cannot be declared")  # pragma: no cover - refused earlier


def _decode_text(value: Any, declared: type, where: str) -> Any:
    """An instant's count, a date or a time of day, from the one text each is written as."""

    write, read = _TEXTS[declared]
    one = f"{'an' if declared is Instant else 'a'} {declared.__name__}"
    if type(value) is not str:
        raise _refuse(where, f"expected the text of {one}, found {_found(value)}")
    try:
        decoded = read(value)
    except ValueError as refused:
        raise _refuse(where, f"{value!r} is not the text of {one}") from refused
    if write(decoded) != value:
        raise _refuse(where, f"{value!r} is not the text {one} is written as")
    _require(decoded, declared, where)
    return decoded


def _decode_key(value: Any, declared: Any, where: str) -> Any:
    """A mapping key from its JSON text: what ``json.dumps`` writes for each key type."""

    declared = _unwrap(declared)
    if type(value) is not str:
        raise _refuse(where, f"expected a key's text, found {_found(value)}")
    if declared is str:
        return value
    if declared is Instant:
        return _decode_text(value, declared, where)
    if declared is bool:
        if value not in ("true", "false"):
            raise _refuse(where, f"{value!r} is not a bool key")
        return value == "true"
    if isinstance(declared, type) and issubclass(declared, Enum):
        raw: Any = value
        if issubclass(declared, int):
            raw = _decode_key(value, int, where)
        return _decode_enum(raw, declared, where)
    try:
        decoded = int(value) if declared is int else float(value)
    except ValueError as refused:
        raise _refuse(where, f"{value!r} is not a {declared.__name__} key") from refused
    if (declared is int and str(decoded) != value) or (
        declared is float and repr(decoded) != value
    ):
        article = "an int" if declared is int else "a float"
        raise _refuse(where, f"{value!r} is not the text {article} key is written as")
    return decoded
