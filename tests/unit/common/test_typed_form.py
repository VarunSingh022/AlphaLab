"""Values written with the type of each, and read back as exactly what was written (v4.4, ADR-0093).

Three promises, each held apart from the code that makes it:

* **What a form is.** Every type's text is pinned, since payloads are kept in it.
* **Reading is the inverse of writing.** Held over a seeded sample of nested values
  by a comparison written here, which knows nothing of the form.
* **One value, one text.** Damaging every part of a form ten ways either is refused,
  by the one declared error, or reads as a value whose own form is the damaged one:
  never as something the text does not say.
"""

from __future__ import annotations

import collections
import enum
import functools
import io
import json
import math
import random
from collections.abc import Callable, Iterator, Mapping
from dataclasses import InitVar, dataclass, field
from datetime import UTC, date, datetime, time, timedelta, timezone, tzinfo
from decimal import Decimal
from types import MappingProxyType
from typing import Any, NamedTuple
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest

from alphalab.common.exceptions import AlphaLabValidationError
from alphalab.common.instant import Instant
from alphalab.common.typed_form import (
    DEEPEST,
    classes_by_name,
    form_text,
    named_classes,
    same_typed,
    typed_form,
    typed_value,
)


class Side(enum.StrEnum):
    BUY = "buy"
    SELL = "sell"


class Mode(enum.Enum):
    FAST = 1
    PAIR = (2, 3)


class Level(enum.IntEnum):
    LOW = 1


class Access(enum.Flag):
    WRITE = 2
    READ = 1
    BOTH = 3


class Mask(enum.Flag):
    """``HIGH`` names two bits no member of one bit does."""

    LOW = 1
    HIGH = 24


class Kept(enum.IntFlag, boundary=enum.KEEP):
    A = 1


class Point(NamedTuple):
    x: int
    y: Any = None


@dataclass(frozen=True)
class Window:
    fast: int
    slow: Any = 20

    def __post_init__(self) -> None:
        if self.fast < 0:
            raise ValueError(f"a window of {self.fast}")


@dataclass(frozen=True)
class Derived:
    """One field given, one computed from it, and one kept for itself."""

    base: int
    double: int = field(init=False)
    index: object = field(init=False, compare=False, default_factory=object)

    def __post_init__(self) -> None:
        object.__setattr__(self, "double", self.base * 2)


@dataclass(frozen=True)
class Scaled:
    """Given in basis points, held as a fraction: it does not rebuild from what it holds."""

    limit: Decimal

    def __post_init__(self) -> None:
        object.__setattr__(self, "limit", self.limit / 10_000)


@dataclass(frozen=True)
class Sorted:
    """Whatever order its names come in, it holds them in one: it rebuilds from what it holds."""

    names: tuple[str, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "names", tuple(sorted(self.names)))


@dataclass
class Noted(dict[str, int]):
    """A dataclass that is a dict too, and would hold what its fields do not say."""

    note: str = ""


@dataclass(frozen=True)
class Needs:
    """Its constructor takes what none of its fields holds."""

    base: int
    scale: InitVar[int]

    def __post_init__(self, scale: int) -> None:
        object.__setattr__(self, "base", self.base * scale)


@dataclass(slots=True)
class Half:
    first: int
    second: int = field(init=False)


class Fixed(tzinfo):
    """A zone of a caller's own, which no name brings back."""

    def utcoffset(self, _: datetime | None) -> timedelta:
        return timedelta(hours=1)

    def tzname(self, _: datetime | None) -> str:
        return "FIXED"

    def dst(self, _: datetime | None) -> timedelta:
        return timedelta(0)


CLASSES = (Side, Mode, Level, Access, Mask, Point, Window, Derived, Scaled, Sorted)
INDIA = timezone(timedelta(hours=5, minutes=30))
NEW_YORK = ZoneInfo("America/New_York")


def _read(form: Any) -> Any:
    """``form`` read from its own text, as a payload is."""

    return typed_value(json.loads(form_text(form)), CLASSES, "v")


def _same(left: Any, right: Any) -> None:
    """The two are of the same types and contents at every depth, asked without the form."""

    assert type(left) is type(right), (left, right)
    if isinstance(left, dict | MappingProxyType):
        assert len(left) == len(right)
        for one, other in zip(left.items(), right.items(), strict=True):
            _same(one[0], other[0])
            _same(one[1], other[1])
    elif isinstance(left, collections.deque):
        assert left.maxlen == right.maxlen
        _same(list(left), list(right))
    elif isinstance(left, list | tuple):
        assert len(left) == len(right)
        for one, other in zip(left, right, strict=True):
            _same(one, other)
    elif isinstance(left, set | frozenset):
        rest = list(right)
        for one in left:
            match = next(other for other in rest if type(other) is type(one) and other == one)
            _same(one, match)
            rest.remove(match)
        assert not rest
    elif isinstance(left, Window | Derived | Scaled | Sorted):
        kept = {name: value for name, value in vars(left).items() if name != "index"}
        for name, value in kept.items():
            _same(value, vars(right)[name])
    elif isinstance(left, Instant):
        assert left.nanoseconds == right.nanoseconds
    elif isinstance(left, float):
        assert left == right and math.copysign(1.0, left) == math.copysign(1.0, right)
    elif isinstance(left, Decimal):
        assert left.as_tuple() == right.as_tuple()
    elif isinstance(left, time | datetime):
        assert left.replace(tzinfo=None) == right.replace(tzinfo=None)
        assert left.fold == right.fold
        _same(left.tzinfo, right.tzinfo)
    elif isinstance(left, ZoneInfo):
        assert left.key == right.key
    elif isinstance(left, timezone):
        assert left == right and left.tzname(None) == right.tzname(None)
    else:
        assert left == right


# --------------------------------------------------------------------------- #
# What a form is
# --------------------------------------------------------------------------- #

NATIVE: tuple[Any, ...] = (
    *(None, True, False, 0, -(2**70), 10**4300 - 1),
    *(1.5, -0.0, 1e22, 1.7976931348623157e308, 5e-324),
    *("", 'é\n"{}', "\ud800"),
    *([], [1, [2.0, ["x", None]]]),
)

WRITTEN: tuple[tuple[Any, Any], ...] = (
    (Decimal("2.50"), {"decimal": "2.50"}),
    (Decimal("-0"), {"decimal": "-0"}),
    (Decimal("1E+3"), {"decimal": "1E+3"}),
    (Decimal("Infinity"), {"decimal": "Infinity"}),
    (math.inf, {"float": "inf"}),
    (-math.inf, {"float": "-inf"}),
    (UUID(int=7), {"uuid": "00000000-0000-0000-0000-000000000007"}),
    (Instant(nanoseconds=1_700_000_000_000_000_100), {"instant": "1700000000000000100ns"}),
    (date(2026, 1, 5), {"date": "2026-01-05"}),
    (time(9, 30), {"time": ["09:30:00", None, 0]}),
    (
        time(1, 30, 0, 5, tzinfo=NEW_YORK, fold=1),
        {"time": ["01:30:00.000005", {"zoneinfo": "America/New_York"}, 1]},
    ),
    (datetime(2026, 1, 5, 9, 30), {"datetime": ["2026-01-05T09:30:00", None, 0]}),
    (
        datetime(2026, 1, 5, tzinfo=UTC),
        {"datetime": ["2026-01-05T00:00:00", {"timezone": [[0, 0, 0], None]}, 0]},
    ),
    (
        datetime(2026, 11, 1, 1, 30, tzinfo=NEW_YORK, fold=1),
        {"datetime": ["2026-11-01T01:30:00", {"zoneinfo": "America/New_York"}, 1]},
    ),
    (timedelta(days=-1, seconds=5, microseconds=7), {"timedelta": [-1, 5, 7]}),
    (INDIA, {"timezone": [[0, 19_800, 0], None]}),
    (timezone(timedelta(hours=-3), "BRT"), {"timezone": [[-1, 75_600, 0], "BRT"]}),
    (NEW_YORK, {"zoneinfo": "America/New_York"}),
    ((1, "a"), {"tuple": [1, "a"]}),
    ((), {"tuple": []}),
    (collections.deque([Decimal(2), "a"]), {"deque": [[{"decimal": "2"}, "a"], None]}),
    (collections.deque([1, 2, 3], maxlen=2), {"deque": [[2, 3], 2]}),
    ({3, 1, 20}, {"set": [1, 20, 3]}),
    (frozenset({"b", "a"}), {"frozenset": ["a", "b"]}),
    ({}, {"dict": []}),
    ({"b": 1, "a": Decimal(2)}, {"dict": [["b", 1], ["a", {"decimal": "2"}]]}),
    ({1: "one", (2, 3): None}, {"dict": [[1, "one"], [{"tuple": [2, 3]}, None]]}),
    ({"decimal": "2.50"}, {"dict": [["decimal", "2.50"]]}),
    (MappingProxyType({"a": 1}), {"mappingproxy": [["a", 1]]}),
    (Side.BUY, {"enum": ["Side", "BUY"]}),
    (Mode.PAIR, {"enum": ["Mode", "PAIR"]}),
    (Level.LOW, {"enum": ["Level", "LOW"]}),
    (Access.READ | Access.WRITE, {"enum": ["Access", "READ", "WRITE"]}),
    (Access(0), {"enum": ["Access"]}),
    (Mask.HIGH | Mask.LOW, {"enum": ["Mask", "HIGH", "LOW"]}),
    (Point(1), {"namedtuple": ["Point", {"x": 1, "y": None}]}),
    (Window(5), {"dataclass": ["Window", {"fast": 5, "slow": 20}]}),
    (Derived(4), {"dataclass": ["Derived", {"base": 4, "double": 8}]}),
    (Sorted(("b", "a")), {"dataclass": ["Sorted", {"names": {"tuple": ["a", "b"]}}]}),
)


@pytest.mark.parametrize("value", NATIVE, ids=lambda value: type(value).__name__)
def test_what_json_reads_back_as_itself_is_written_as_itself(value: Any) -> None:
    form, classes = typed_form(value)

    assert classes == ()
    _same(form, value)
    _same(_read(form), value)


@pytest.mark.parametrize(("value", "form"), WRITTEN, ids=lambda value: type(value).__name__)
def test_everything_else_is_named_for_its_type(value: Any, form: Any) -> None:
    written, classes = typed_form(value)

    assert form_text(written) == form_text(form)
    assert {cls.__qualname__ for cls in classes} == set(named_classes(form))
    _same(_read(form), value)


def test_what_is_read_shares_nothing_with_what_was_written() -> None:
    value = {"windows": [5, 20], "sides": {Side.BUY}}
    form, _ = typed_form(value)
    first, second = _read(form), _read(form)
    value["windows"].append(60)  # type: ignore[attr-defined]
    first["sides"].clear()

    assert second == {"windows": [5, 20], "sides": {Side.BUY}}


# --------------------------------------------------------------------------- #
# Reading is the inverse of writing
# --------------------------------------------------------------------------- #

_ZONES = (UTC, INDIA, timezone(timedelta(seconds=17, microseconds=3)), NEW_YORK, None)


class _Values:
    """Seeded nested values of every kept type."""

    def __init__(self, seed: int) -> None:
        self.rng = random.Random(seed)
        self._scalars: tuple[Callable[[], Any], ...] = (
            lambda: self.rng.choice([None, True, False]),
            lambda: self.rng.randint(-(10**30), 10**30),
            lambda: self.rng.choice([0.0, -0.0, math.inf, -math.inf, 1e300, self.rng.random()]),
            lambda: "".join(self.rng.choices('ab{}"\\é\n', k=self.rng.randint(0, 5))),
            lambda: Decimal(self.rng.randint(-(10**6), 10**6)).scaleb(self.rng.randint(-9, 9)),
            lambda: UUID(int=self.rng.getrandbits(128)),
            lambda: Instant(nanoseconds=self.rng.randint(-(10**19), 10**19)),
            lambda: date.fromordinal(self.rng.randint(1, 3_652_059)),
            lambda: self._clock().time().replace(tzinfo=self.rng.choice(_ZONES)),
            self._clock,
            lambda: timedelta(microseconds=self.rng.randint(-(10**15), 10**15)),
            lambda: self.rng.choice(
                [Side.SELL, Mode.PAIR, Level.LOW, Access(self.rng.randrange(4))]
            ),
        )

    def _clock(self) -> datetime:
        start = datetime(1970, 1, 1, tzinfo=self.rng.choice(_ZONES), fold=self.rng.randrange(2))
        return start.replace(
            year=self.rng.randint(1, 9999),
            hour=self.rng.randrange(24),
            microsecond=self.rng.choice([0, 7]),
        )

    def key(self, depth: int) -> Any:
        """One that can be a mapping's key or a set's member."""

        if depth and self.rng.random() < 0.3:
            some = [self.key(depth - 1) for _ in range(self.rng.randint(0, 3))]
            return self.rng.choice(
                [tuple(some), frozenset(some), Point(1, tuple(some)), Window(2, tuple(some))]
            )
        return self.rng.choice(self._scalars)()

    def value(self, depth: int) -> Any:
        if not depth or self.rng.random() < 0.3:
            return self.key(1)
        count = self.rng.randint(0, 4)
        held = [self.value(depth - 1) for _ in range(count)]
        pairs = {self.key(1): item for item in held}
        return self.rng.choice(
            [
                held,
                tuple(held),
                collections.deque(held, maxlen=self.rng.choice([None, count, count + 2])),
                pairs,
                MappingProxyType(pairs),
                set(pairs),
                Point(count, held),
                Window(count, held),
                Derived(count),
            ]
        )


def test_a_nested_value_reads_back_as_exactly_what_it_was() -> None:
    """Three thousand, each of whose own form is the text it was read from."""

    values = _Values(20261226)
    for _ in range(3_000):
        value = values.value(4)
        text = form_text(typed_form(value)[0])
        read = typed_value(json.loads(text), CLASSES)

        _same(value, read)
        assert form_text(typed_form(read)[0]) == text
        assert same_typed(value, read)


@pytest.mark.parametrize(
    ("left", "right"),
    [
        (1, 1.0),
        (1, True),
        (0.0, -0.0),
        ("buy", Side.BUY),
        (Decimal("2.5"), Decimal("2.50")),
        ([1], (1,)),
        ({"a": 1}, MappingProxyType({"a": 1})),
        ({"a": 1, "b": 2}, {"b": 2, "a": 1}),
        ({1}, frozenset({1})),
        (Point(1, 2), (1, 2)),
        (datetime(2026, 1, 5, tzinfo=UTC), datetime(2026, 1, 5, 5, 30, tzinfo=INDIA)),
        (Window(1, 2), Window(1, 2.0)),
    ],
    ids=repr,
)
def test_two_that_python_calls_equal_are_two_values(left: Any, right: Any) -> None:
    assert not same_typed(left, right)
    assert same_typed(left, left) and same_typed(right, right)


def test_what_has_no_form_is_the_same_as_nothing() -> None:
    assert not same_typed(math.nan, math.nan)
    assert not same_typed(object(), 1)


# --------------------------------------------------------------------------- #
# What is not kept is refused, by where it is
# --------------------------------------------------------------------------- #


def _cycle() -> list[Any]:
    inside: dict[str, Any] = {"deeper": ()}
    outer = [1, inside]
    inside["deeper"] = (outer,)
    return outer


def _twin(value: int) -> Any:
    """Of a class made anew at each call: two of them share its name and nothing else."""

    @dataclass(frozen=True)
    class Twin:
        x: int

    return Twin(value)


def _noted() -> Noted:
    noted = Noted("a")
    noted["held"] = 1
    return noted


class _Text(str):
    __slots__ = ()


UNKEPT: tuple[tuple[str, Any, str], ...] = (
    ("nan", {"limit": math.nan}, r"^v\['limit'\]: nan is not a number"),
    ("decimal nan", (Decimal("NaN"),), r"^v\[0\]: Decimal\('NaN'\) is not a number"),
    ("signalling nan", Decimal("sNaN"), r"^v: Decimal\('sNaN'\) cannot convert signaling NaN"),
    ("too many digits", [10**4300], r"^v\[0\]: is a whole number of more than 4,300 digits$"),
    ("negative digits", -(10**4300), "more than 4,300 digits"),
    ("object", {"a": [object()]}, r"^v\['a'\]\[0\]: a builtins\.object is not kept with its type"),
    ("class", Window, r"^v: a builtins\.type is not kept"),
    ("function", math.sqrt, "builtin_function_or_method is not kept"),
    ("bytes", b"x", r"builtins\.bytes is not kept"),
    ("complex", 1j, r"builtins\.complex is not kept"),
    ("range", range(3), r"builtins\.range is not kept"),
    ("ordered dict", collections.OrderedDict(a=1), r"collections\.OrderedDict is not kept"),
    ("counter", collections.Counter("a"), r"collections\.Counter is not kept"),
    ("text of another type", _Text("x"), "_Text is not kept"),
    (
        "another mapping's view",
        MappingProxyType(collections.OrderedDict(a=1)),
        r"^v: is a read-only view of a collections\.OrderedDict, not of a dict$",
    ),
    ("a zone of one's own", datetime(2026, 1, 5, tzinfo=Fixed()), "in the zone of a .*Fixed; give"),
    ("a zone's own class", Fixed(), "Fixed is not kept"),
    ("a bit with no name", Kept(9), r"^v: <Kept\.A\|8: 9> holds a bit no Kept member names$"),
    ("a dataclass and a dict", _noted(), "Noted is not kept with its type; what is: "),
    ("a field never set", Half(1), r"^v\.second: was never set$"),
    ("a key", {(1, b"x"): 1}, r"^v key\[1\]: a builtins\.bytes is not kept"),
    ("a member", {b"x"}, r"^v member: a builtins\.bytes is not kept"),
    ("a field", Window(1, b"x"), r"^v\.slow: a builtins\.bytes is not kept"),
    ("itself", _cycle(), r"^v\[1\]\['deeper'\]\[0\]: holds itself, a list that would never end$"),
    ("two classes of a name", (_twin(1), _twin(1)), r"^v\[1\]: .*Twin and .*Twin are two classes"),
)


@pytest.mark.parametrize(
    ("value", "message"), [row[1:] for row in UNKEPT], ids=[r[0] for r in UNKEPT]
)
def test_a_value_with_no_form_is_refused_by_where_it_is(value: Any, message: str) -> None:
    with pytest.raises(AlphaLabValidationError, match=message):
        typed_form(value, "v")


#: The smallest zone file there is: its header, one offset of nothing, and its name.
_ZONE_FILE = (
    b"TZif"
    + bytes(16)
    + b"".join(count.to_bytes(4) for count in (0, 0, 0, 0, 1, 4))
    + bytes(6)
    + b"UTC\0"
)


def test_a_zone_read_from_a_file_has_no_name_to_find_it_by() -> None:
    with pytest.raises(AlphaLabValidationError, match="read from a file, with no name"):
        typed_form(ZoneInfo.from_file(io.BytesIO(_ZONE_FILE)))


def test_a_value_held_twice_is_not_one_that_holds_itself() -> None:
    shared = [1]
    read = _read(typed_form({"a": shared, "b": (shared, shared)})[0])

    assert read == {"a": [1], "b": ([1], [1])}
    assert read["b"][0] is not read["b"][1], "it is written twice, and reads back as two"


CONTAINERS: tuple[Callable[[Any], Any], ...] = (
    lambda inner: [inner],
    lambda inner: (inner,),
    lambda inner: collections.deque([inner], maxlen=3),
    lambda inner: {"k": inner},
    lambda inner: MappingProxyType({"k": inner}),
    lambda inner: frozenset({inner}),
    lambda inner: Point(1, inner),
    lambda inner: Window(1, inner),
)


def _nested(wrap: Callable[[Any], Any], times: int) -> Any:
    return functools.reduce(lambda inner, _: wrap(inner), range(times), 1)


@pytest.mark.parametrize("wrap", CONTAINERS, ids=lambda wrap: type(wrap(1)).__name__)
def test_a_value_may_be_a_hundred_containers_deep(wrap: Callable[[Any], Any]) -> None:
    """The writer and the reader stop at one depth, the same one on every interpreter."""

    form, classes = typed_form(_nested(wrap, DEEPEST))
    assert DEEPEST == 100
    assert form_text(typed_form(typed_value(form, classes))[0]) == form_text(form)

    with pytest.raises(AlphaLabValidationError, match="is more than 100 containers deep"):
        typed_form(_nested(wrap, DEEPEST + 1))
    around = form_text(typed_form(wrap("HOLE"))[0])
    deeper = json.loads(around.replace('"HOLE"', form_text(form)))
    with pytest.raises(AlphaLabValidationError, match="is more than 100 containers deep"):
        typed_value(deeper, classes)
    with pytest.raises(AlphaLabValidationError, match="is more than 100 containers deep"):
        named_classes(deeper)


def test_a_mappings_key_is_as_deep_as_its_value() -> None:
    def keyed(times: int) -> dict[Any, int]:
        return {_nested(lambda inner: (inner,), times): 1}

    form, _ = typed_form(keyed(DEEPEST - 1))
    assert typed_value(form, ()) == keyed(DEEPEST - 1)
    with pytest.raises(AlphaLabValidationError, match="is more than 100 containers deep"):
        typed_form(keyed(DEEPEST))
    deeper = json.loads(form_text(form).replace("1", '{"tuple":[1]}', 1))
    with pytest.raises(AlphaLabValidationError, match="is more than 100 containers deep"):
        typed_value(deeper, ())


# --------------------------------------------------------------------------- #
# One text, and no other
# --------------------------------------------------------------------------- #

OTHERWISE: tuple[tuple[str, Any, str], ...] = (
    ("no tag", {}, r"^v: \{\} is not one value, named for its type$"),
    ("two tags", {"date": "2026-01-05", "uuid": ""}, "is not one value, named for its type"),
    ("another tag", {"money": "1"}, r"^v: 'money' names no type this release keeps$"),
    ("a finite float", {"float": "1.5"}, "'1.5' is not how a float is written"),
    ("another infinity", {"float": "Infinity"}, "'Infinity' is not how a float is written"),
    ("not a decimal", {"decimal": "two"}, "'two' is not how a decimal is written"),
    ("a decimal's number", {"decimal": 2.5}, "2.5 is not how a decimal is written"),
    ("a padded decimal", {"decimal": " 2.5"}, "is not how a decimal is written"),
    ("a decimal nan", {"decimal": "NaN"}, "'NaN' is not how a decimal is written"),
    ("a decimal's exponent", {"decimal": "1e3"}, "is not how a decimal is written"),
    ("a uuid unhyphened", {"uuid": "0" * 32}, "is not how a uuid is written"),
    ("a uuid's number", {"uuid": 7}, "7 is not how a uuid is written"),
    ("an instant in seconds", {"instant": 1.5}, "1.5 is not how an instant is written"),
    ("an instant's zeros", {"instant": "007ns"}, "is not how an instant is written"),
    ("a basic date", {"date": "20260105"}, "is not how a date is written"),
    ("a week's date", {"date": "2026-W02-1"}, "is not how a date is written"),
    ("no such day", {"date": "2026-02-30"}, "is not how a date is written"),
    ("a short time", {"time": ["09:30", None, 0]}, "is not how a time is written"),
    ("a time's offset", {"time": ["09:30:00+01:00", None, 0]}, "is not how a time is written"),
    ("a time alone", {"time": "09:30:00"}, "is not how a time is written"),
    ("midnight's other name", {"datetime": ["2026-01-05T24:00:00", None, 0]}, "is not how"),
    ("another separator", {"datetime": ["2026-01-05 09:30:00", None, 0]}, "is not how"),
    ("a third fold", {"datetime": ["2026-01-05T09:30:00", None, 2]}, "is not how"),
    ("a fold that is a bool", {"time": ["09:30:00", None, True]}, "is not how"),
    ("a zone by its text", {"time": ["09:30:00", "UTC", 0]}, "is not how"),
    ("a zone of another tag", {"time": ["09:30:00", {"zone": "UTC"}, 0]}, "is not how"),
    ("a span carried over", {"timedelta": [0, 90_000, 0]}, "is not how a timedelta is written"),
    ("a span of two", {"timedelta": [0, 1]}, "is not how a timedelta is written"),
    ("a span too long", {"timedelta": [10**10, 0, 0]}, "is not how a timedelta is written"),
    ("a day's offset", {"timezone": [[1, 0, 0], None]}, "is not how a timezone is written"),
    ("an offset's own name", {"timezone": [[0, 0, 0], "UTC"]}, "is not how a timezone is written"),
    ("a zone's path", {"zoneinfo": "../UTC"}, "is not how a zoneinfo is written"),
    ("no zone's name", {"zoneinfo": ""}, "is not how a zoneinfo is written"),
    ("a zone's number", {"zoneinfo": 5}, "is not how a zoneinfo is written"),
    ("a tuple of a mapping", {"tuple": {}}, r"expected a list of what it holds, found \{\}"),
    ("a deque of one part", {"deque": [[1]]}, "is not what a deque holds and the most it may"),
    (
        "a deque of a mapping",
        {"deque": [{}, None]},
        r"expected a list of what it holds, found \{\}",
    ),
    ("a deque past its length", {"deque": [[1, 2], 1]}, "holds 2 and may hold 1"),
    ("a deque's length below none", {"deque": [[], -1]}, "holds 0 and may hold -1"),
    ("a deque's length by a bool", {"deque": [[], True]}, "holds 0 and may hold True"),
    ("members out of order", {"set": [2, 1]}, "written once each, sorted by their texts"),
    ("a member twice", {"frozenset": [1, 1]}, "written once each, sorted by their texts"),
    ("two members equal", {"set": [1, 1.0]}, "holds two members that are equal"),
    (
        "a list for a member",
        {"set": [[1]]},
        r"cannot be a member or a key: .*unhashable type",
    ),
    ("a mapping's object", {"dict": {"a": 1}}, "expected pairs of a key and its value"),
    ("half a pair", {"dict": [["a"]]}, "expected pairs of a key and its value"),
    ("a key twice", {"dict": [["a", 1], ["a", 2]]}, "holds two keys that are equal"),
    ("two keys equal", {"dict": [[1, 1], [True, 2]]}, "holds two keys that are equal"),
    ("a list for a key", {"dict": [[[1], 1]]}, "holds what cannot be a member or a key"),
    ("an enum's text", {"enum": "Side.BUY"}, "is not an enum's name and its member's"),
    ("an enum of nothing", {"enum": []}, "is not an enum's name and its member's"),
    ("an enum's value", {"enum": ["Mode", 1]}, "is not an enum's name and its member's"),
    ("no member", {"enum": ["Side"]}, "names 0 members of Side, which combines none"),
    ("two members", {"enum": ["Side", "BUY", "SELL"]}, "names 2 members of Side"),
    ("a flag out of order", {"enum": ["Access", "WRITE", "READ"]}, "twice or out of their order"),
    ("a flag twice", {"enum": ["Access", "READ", "READ"]}, "twice or out of their order"),
    ("a record's name", {"dataclass": ["Window"]}, "is not a class's name and its fields"),
    ("a record's list", {"dataclass": ["Window", [5]]}, "is not a class's name and its fields"),
    ("a number that is not one", [math.nan], r"^v: is not JSON: "),
    ("what JSON does not hold", [Decimal(1)], r"^v: is not JSON: "),
)


@pytest.mark.parametrize(
    ("form", "message"), [r[1:] for r in OTHERWISE], ids=[r[0] for r in OTHERWISE]
)
def test_any_other_spelling_is_refused(form: Any, message: str) -> None:
    with pytest.raises(AlphaLabValidationError, match=message):
        typed_value(form, CLASSES, "v")


def _parts(form: Any, at: tuple[Any, ...] = ()) -> Iterator[tuple[Any, ...]]:
    yield at
    for key, inner in (
        form.items() if type(form) is dict else enumerate(form) if type(form) is list else ()
    ):
        yield from _parts(inner, (*at, key))


def _damaged(form: Any, at: tuple[Any, ...], change: Callable[[Any], Any]) -> Any:
    if not at:
        return change(form)
    copied = form.copy()
    copied[at[0]] = _damaged(form[at[0]], at[1:], change)
    return copied


DAMAGE: Mapping[str, Callable[[Any], Any]] = {
    "null": lambda _: None,
    "true": lambda _: True,
    "number": lambda _: 7,
    "real": lambda _: 7.5,
    "text": lambda _: "7",
    "list": lambda _: [],
    "object": lambda _: {},
    "wrapped": lambda part: [part],
    "named": lambda part: {"decimal": part},
    "reversed": lambda part: part[::-1] if type(part) in (str, list) else part,
    "longer": lambda part: part + part if type(part) in (str, list) else part,
}


def test_a_damaged_form_is_refused_or_is_the_form_of_what_it_reads_as() -> None:
    """No damage is read as a value the text does not say, and none escapes as another error."""

    values = _Values(4)
    forms = [form for _, form in WRITTEN] + [typed_form(values.value(4))[0] for _ in range(12)]
    refused = read_as = 0
    for form in forms:
        for at in _parts(form):
            for change in DAMAGE.values():
                damaged = _damaged(form, at, change)
                try:
                    named_classes(damaged)
                except AlphaLabValidationError:
                    named = False
                else:
                    named = True
                try:
                    value = typed_value(damaged, CLASSES)
                except AlphaLabValidationError:
                    refused += 1
                    continue
                read_as += 1
                assert named, "what reads with its classes reads without them"
                assert form_text(typed_form(value)[0]) == form_text(damaged)
    assert refused > 3_000 and read_as > 1_000


# --------------------------------------------------------------------------- #
# The classes a form names are the caller's
# --------------------------------------------------------------------------- #


def test_a_form_names_the_classes_it_needs_and_reads_with_no_other() -> None:
    value = {Side.BUY: Window(5, Point(1, Mode.FAST)), Side.SELL: Window(1)}
    form, classes = typed_form(value)

    assert classes == (Side, Window, Point, Mode), "in the order they are met"
    assert named_classes(form) == ("Side", "Window", "Point", "Mode")
    assert typed_value(form, classes) == value
    with pytest.raises(
        AlphaLabValidationError, match="is of the class Mode, which was not supplied"
    ):
        typed_value(form, (Side, Window, Point))


def test_two_classes_of_one_name_cannot_both_be_supplied() -> None:
    one, other = _twin(1), _twin(1)
    assert classes_by_name((type(one), type(one))) == {type(one).__qualname__: type(one)}
    with pytest.raises(AlphaLabValidationError, match="are two classes of one name"):
        classes_by_name((type(one), type(other)))


@pytest.mark.parametrize("cls", [int, dict, Decimal, _Text, Noted, Fixed, "Side"], ids=repr)
def test_only_a_class_that_is_written_by_name_is_supplied(cls: Any) -> None:
    with pytest.raises(AlphaLabValidationError, match="no other class is written by name"):
        typed_value(1, (cls,))


def test_a_class_supplied_is_of_the_kind_its_values_were_written_as() -> None:
    form = {"namedtuple": ["Window", {"fast": 5}]}
    with pytest.raises(
        AlphaLabValidationError, match="is written as namedtuple, and the class supp"
    ):
        typed_value(form, CLASSES)
    both = [{"enum": ["Side", "BUY"]}, {"dataclass": ["Side", {}]}]
    with pytest.raises(AlphaLabValidationError, match="Side is written as enum and as dataclass"):
        named_classes(both)


def test_a_class_that_changed_reads_what_it_still_can() -> None:
    """A field added with a default reads at it, and a member kept as an alias as its own."""

    @dataclass(frozen=True)
    class Window:
        fast: int
        slow: Any = 20
        width: Decimal = Decimal("2")

    class Side(enum.StrEnum):
        LONG = "buy"
        BUY = "buy"

    def renamed(cls: Any) -> Any:
        cls.__qualname__ = cls.__name__
        return cls

    form, _ = typed_form({"side": globals()["Side"].BUY, "window": globals()["Window"](5, 60)})
    read = typed_value(form, (renamed(Window), renamed(Side)))
    assert read == {"side": Side.LONG, "window": Window(5, 60, Decimal("2"))}


CHANGED: tuple[tuple[str, Any, str], ...] = (
    (
        "a field it lost",
        {"dataclass": ["Window", {"fast": 5, "width": 1}]},
        r"^v: Window has no field 'width'$",
    ),
    (
        "a field it needs",
        {"dataclass": ["Window", {"slow": 5}]},
        r"^v: Window refused what was recorded: .*missing 1 required positional argument: 'fast'",
    ),
    (
        "a constraint",
        {"dataclass": ["Window", {"fast": -5}]},
        r"^v: Window refused what was recorded: a window of -5$",
    ),
    ("a member it lost", {"enum": ["Side", "HOLD"]}, r"^v: Side has no member 'HOLD'$"),
    ("a flag it lost", {"enum": ["Access", "RUN"]}, r"^v: Access has no member 'RUN'$"),
    (
        "a value it computes otherwise",
        {"dataclass": ["Derived", {"base": 4, "double": 9}]},
        r"^v\.double: Derived makes 8 of the 9 it is given$",
    ),
    (
        "a value it changes",
        {"dataclass": ["Scaled", {"limit": {"decimal": "0.0005"}}]},
        r"^v\.limit: Scaled makes Decimal\('5E-8'\) of the Decimal\('0\.0005'\) it is given$",
    ),
    (
        "a value of another type",
        {"dataclass": ["Derived", {"base": 4, "double": 8.0}]},
        r"^v\.double: Derived makes 8 of the 8\.0 it is given$",
    ),
)


@pytest.mark.parametrize(
    ("form", "message"), [row[1:] for row in CHANGED], ids=[r[0] for r in CHANGED]
)
def test_a_class_that_makes_something_else_of_a_record_is_refused(form: Any, message: str) -> None:
    with pytest.raises(AlphaLabValidationError, match=message):
        typed_value(form, CLASSES, "v")


def test_a_class_that_needs_more_than_its_fields_is_refused() -> None:
    form, classes = typed_form(Needs(2, 3))
    assert form == {"dataclass": ["Needs", {"base": 6}]}
    with pytest.raises(AlphaLabValidationError, match=r"Needs refused .*'scale'"):
        typed_value(form, classes)


def test_a_zone_this_host_does_not_have_is_named() -> None:
    """The form is one all the same: its zone is only another host's."""

    form = [{"zoneinfo": "Mars/Olympus"}, {"time": ["09:30:00", {"zoneinfo": "Mars/Olympus"}, 0]}]
    assert named_classes(form) == ()
    for part in form:
        with pytest.raises(
            AlphaLabValidationError, match="is in a time zone this host does not have"
        ):
            typed_value(part, ())
