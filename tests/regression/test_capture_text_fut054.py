"""A step's entries written by one function a kind, every byte the same (v4.4, FUT-054, PC-07).

D-16 made a record cheaper and left what a capture adds where it was, so its
share of a run rose, and hosted Linux read 15.59 percent under CPython 3.14 at
``edfdc0e``: over PC-07's 15. The capture's own work was made cheaper, output for
output:

* each kind of record is written by a function built for it, which writes a field
  that holds the text, the Decimal, the finite float or the None it declares where
  it stands, and hands any other to its type's writer; whether every plain field
  holds what it declares is asked once a record (LIM-013);
* an order's id is written from the text it keeps;
* a step's four lists are put together in one write;
* a reader that follows a log takes the one entry it gained without a slice.

Each is held here to ``serialize``, whatever a field declares and whatever it
holds. The writer as a whole is held to it by test_capture_writer.
"""

from __future__ import annotations

import inspect
import itertools
import json
import math
import subprocess
import sys
from dataclasses import dataclass, field, fields, is_dataclass, make_dataclass
from decimal import Decimal
from enum import Enum, StrEnum
from pathlib import Path
from types import UnionType
from typing import TYPE_CHECKING, Any, NewType, get_args, get_origin, get_type_hints
from uuid import UUID

import pytest

import alphalab.backtesting.capture as capture
import alphalab.oms.events as order_events
from alphalab.analytics.engine import PortfolioSnapshot
from alphalab.backtesting.capture import (
    EVERY_INSTANT,
    CaptureSpec,
    CashFlows,
    Costs,
    Insolvency,
    ReturnExtractor,
    run_captured,
)
from alphalab.core.fill import Fill
from alphalab.oms.ids import OrderId, order_text
from alphalab.oms.order import Order
from alphalab.persistence.exceptions import SerializationError
from alphalab.persistence.serializer import serialize
from alphalab.portfolio.transaction import Transaction
from tests.integration.harness import context_factory, scripted_run

if TYPE_CHECKING:
    from alphalab.nowhere import Unseen  # type: ignore[import-not-found]

NET = ReturnExtractor(EVERY_INSTANT, Costs.NET, CashFlows.INCLUDED, "USD", Insolvency.REFUSE)


def _reference(*logs: Any) -> str:
    return serialize([[[type(entry).__name__, entry] for entry in log] for log in logs])


# --- every kind of entry a trace holds ------------------------------------------------

EVENTS = [
    kind
    for _, kind in inspect.getmembers(order_events, inspect.isclass)
    if is_dataclass(kind) and kind.__module__ == order_events.__name__
]
ENTRIES = [PortfolioSnapshot, Fill, Transaction, *EVENTS]

TEXTS = ["", 'quote " \\ and {brace} %s', "accent é 🦆", "a\nline\x01"]
AMOUNTS = [Decimal("0"), Decimal("-1.50"), Decimal("1E+3"), Decimal("NaN"), Decimal("-0")]
TIMES = [0.0, -0.0, 5e-324, 1e300, 1.5]


def _sample(hint: Any, turn: int) -> Any:
    """A value ``hint`` admits, by ``turn``; on every other turn an optional is None."""

    if isinstance(hint, UnionType):
        chosen = [one for one in get_args(hint) if one is not type(None)]
        return None if turn % 2 else _sample(chosen[turn // 2 % len(chosen)], turn)
    if isinstance(hint, NewType):
        return _sample(hint.__supertype__, turn)
    if hint is str:
        return TEXTS[turn % len(TEXTS)]
    if hint is Decimal:
        return AMOUNTS[turn % len(AMOUNTS)]
    if hint is float:
        return TIMES[turn % len(TIMES)]
    if hint is UUID:
        return UUID(int=turn * 0x1234_5678_9ABC_DEF0 + 1)
    if inspect.isclass(hint) and issubclass(hint, Enum):
        return list(hint)[turn % len(hint)]
    if is_dataclass(hint):
        return _entry(hint, turn)
    if get_origin(hint) is not None:  # the metadata an order and a transaction carry
        return {} if turn % 2 else {"z": "last", "a": TEXTS[turn % len(TEXTS)]}
    raise AssertionError(f"no sample of {hint!r}: a field of a new type needs one")


def _entry(kind: Any, turn: int) -> Any:
    """A ``kind``, unvalidated, its fields holding what they declare: only its text is asked."""

    hints = get_type_hints(kind)
    entry = object.__new__(kind)
    for index, item in enumerate(fields(kind)):
        object.__setattr__(entry, item.name, _sample(hints[item.name], turn + index))
    return entry


@pytest.mark.parametrize("kind", ENTRIES, ids=lambda kind: kind.__name__)
def test_every_kind_of_entry_is_written_as_serialize_writes_it(kind: Any) -> None:
    for turn in range(20):
        entry = _entry(kind, turn)
        other = _entry(kind, turn + 7)
        assert capture._payload([entry], [], [], []) == _reference([entry], [], [], [])
        assert capture._payload([], [entry, other], [], [other]) == _reference(
            [], [entry, other], [], [other]
        )
        assert capture._payload([], [], [other], [entry]) == _reference([], [], [other], [entry])


def test_every_step_of_a_run_is_written_as_serialize_writes_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kinds: set[str] = set()
    steps = 0
    written = capture._payload

    def held(*logs: Any) -> str:
        nonlocal steps
        text = written(*logs)
        assert text == _reference(*logs)
        kinds.update(type(entry).__name__ for log in logs for entry in log)
        steps += 1
        return text

    monkeypatch.setattr(capture, "_payload", held)
    mids = [Decimal(100) + Decimal(i % 7) - Decimal(i) / 40 for i in range(90)]
    plan = {2.0 + i: (Decimal(3) if i % 2 == 0 else Decimal(-2)) for i in range(0, 90, 3)}
    run = scripted_run(
        plan,
        mids,
        "5d3c7a10-6f0e-4c8b-9a51-2b7e8f9d4c31",
        "9b2e4f60-1c7d-4e3a-8f25-6d0a1b3c5e77",
    )
    run_captured(*run, context_factory, capture=CaptureSpec(NET, True))
    assert steps == len(mids) + 2, "the run's initialization, each record, the end of the data"
    assert kinds == {
        "Fill",
        "OrderAccepted",
        "OrderFilled",
        "OrderSubmitted",
        "PortfolioSnapshot",
        "Transaction",
    }


# --- a field that holds what it declares, and one that does not -----------------------


class Side(StrEnum):
    BUY = "buy"


class Colour(Enum):
    RED = 1


class Text(str):
    pass


class Amount(Decimal):
    pass


class Real(float):
    pass


@dataclass(frozen=True)
class Nested:
    b: Any
    a: Any = None


@dataclass(frozen=True)
class Declares:
    """One field for every way a field can declare, or not, what is written in place."""

    text: str
    amount: Decimal
    real: float
    nothing: None
    maybe_text: str | None
    maybe_amount: Decimal | None
    maybe_real: float | None
    several: str | Decimal | float | None
    whole: int
    anything: Any
    items: list[str] = field(default_factory=list)


HELD: list[Any] = [
    "",
    'a "quoted" \\ line\n',
    "é 🦆",
    Text("sub\tclass"),
    Side.BUY,
    Colour.RED,
    Decimal("0"),
    Decimal("-0"),
    Decimal("1E+3"),
    Decimal("sNaN"),
    Amount("2.50"),
    0.0,
    -0.0,
    5e-324,
    1.7976931348623157e308,
    Real(1.5),
    0,
    -7,
    10**30,
    True,
    False,
    None,
    UUID(int=5),
    Nested("x", Decimal("1.0")),
    [],
    [None, 1.5, "x"],
    {},
    {"k": Decimal("0")},
    (),
]


@pytest.mark.parametrize("value", HELD, ids=lambda value: f"{type(value).__name__}-{value!s:.12}")
def test_a_field_is_written_by_what_it_holds_whatever_it_declares(value: Any) -> None:
    names = [item.name for item in fields(Declares)]
    record = Declares(**dict.fromkeys(names, value))
    assert capture._WRITERS[Declares](record) == serialize(record)
    entry = capture._payload([], [], [], [record])
    assert entry == _reference([], [], [], [record])


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_a_record_is_refused_at_its_first_field_that_cannot_be_written(bad: float) -> None:
    """In the fields' order, as ``serialize`` refuses it: a float in place is no exception."""

    unknown: Any = object()
    ordinary: dict[str, Any] = dict.fromkeys((item.name for item in fields(Declares)), "x")
    pairs: list[dict[str, Any]] = [
        {"amount": unknown, "real": bad},  # the nested value first
        {"real": bad, "text": unknown},  # the float first
        {"maybe_real": bad, "several": unknown},
        {"anything": unknown, "maybe_real": bad},
    ]
    for pair in pairs:
        record = Declares(**{**ordinary, **pair})
        with pytest.raises(SerializationError) as written:
            capture._payload([], [record], [], [])
        with pytest.raises(SerializationError) as serialized:
            _reference([], [record], [], [])
        assert str(written.value) == str(serialized.value)


#: A record whose every field holds what it declares, which is written in one piece.
AS_DECLARED: dict[str, Any] = {
    "text": 'a "quoted" text',
    "amount": Decimal("1.50"),
    "real": 2.5,
    "nothing": None,
    "maybe_text": "x",
    "maybe_amount": None,
    "maybe_real": 0.25,
    "several": Decimal("7"),
    "whole": 3,
    "anything": Nested("x", Decimal("1.0")),
    "items": [None, 1.5],
}


@pytest.mark.parametrize("name", list(AS_DECLARED))
@pytest.mark.parametrize("value", HELD, ids=lambda value: f"{type(value).__name__}-{value!s:.12}")
def test_one_field_that_holds_something_else_changes_only_its_own_text(
    name: str, value: Any
) -> None:
    record = Declares(**AS_DECLARED)
    assert capture._WRITERS[Declares](record) == serialize(record)
    other = Declares(**{**AS_DECLARED, name: value})
    assert capture._WRITERS[Declares](other) == serialize(other)
    assert capture._payload([], [], [], [other]) == _reference([], [], [], [other])


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_a_record_as_declared_is_refused_at_its_first_field_too(bad: float) -> None:
    """Whichever way it is written: what a record nests is not written before a plain
    field that cannot be."""

    unknown: Any = object()
    pairs: list[dict[str, Any]] = [
        {"real": bad},
        {"anything": unknown},
        {"amount": bad, "anything": unknown},  # the plain field first
        {"anything": unknown, "real": bad},  # the nested value first
        {"maybe_real": bad, "real": unknown},
        {"items": [bad], "whole": unknown},
    ]
    for pair in pairs:
        record = Declares(**{**AS_DECLARED, **pair})
        with pytest.raises(SerializationError) as written:
            capture._payload([], [], [record], [])
        with pytest.raises(SerializationError) as serialized:
            _reference([], [], [record], [])
        assert str(written.value) == str(serialized.value)


def test_what_a_field_declares_is_found_alone_or_in_a_union() -> None:
    none = type(None)
    assert capture._declared(Declares) == {
        "text": [str],
        "amount": [Decimal],
        "real": [float],
        "nothing": [none],
        "maybe_text": [str, none],
        "maybe_amount": [Decimal, none],
        "maybe_real": [float, none],
        "several": [str, Decimal, float, none],
        "whole": [],
        "anything": [],
        "items": [],
    }


@dataclass(frozen=True)
class Unresolved:
    """A field whose type only a type checker sees."""

    amount: Decimal
    at: float
    unseen: Unseen


def test_a_kind_whose_declarations_cannot_be_resolved_is_written_by_its_writers() -> None:
    assert capture._declared(Unresolved) == {}
    for value, at in itertools.product([None, Decimal("1.0"), Side.BUY, "text"], [1.5, -0.0]):
        record = Unresolved(Decimal("2.50"), at, value)
        assert capture._WRITERS[Unresolved](record) == serialize(record)


class _Asked(capture._Writers):
    """The writers, telling which types were asked for one."""

    def __init__(self) -> None:
        super().__init__(capture._WRITERS)
        self.asked: list[type] = []

    def __getitem__(self, kind: type) -> Any:
        self.asked.append(kind)
        return super().__getitem__(kind)


def test_only_what_is_nested_or_not_as_declared_is_asked_of_a_writer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    writers = _Asked()
    monkeypatch.setattr(capture, "_WRITERS", writers)

    def asked(record: Any) -> list[str]:
        write = capture._record_writer(type(record))
        writers.asked.clear()
        assert write(record) == serialize(record)
        return [kind.__name__ for kind in writers.asked]

    assert asked(_entry(PortfolioSnapshot, 1)) == []
    assert asked(_entry(order_events.OrderFilled, 1)) == ["OrderId"]
    assert asked(_entry(order_events.OrderReplaced, 0)) == ["OrderId"]
    assert asked(_entry(Transaction, 0)) == ["dict", "TransactionType"]
    # A field that does not hold what it declares, and one that is not a finite float.
    five: Any = 5
    point = PortfolioSnapshot(five, Decimal(1), Decimal(1), five, Decimal(0))
    assert asked(point) == ["int", "int"]


_AUDITED_CAPTURES = """
import collections, json, sys
from decimal import Decimal
from alphalab.backtesting import BacktestEngine
from alphalab.backtesting.capture import (
    EVERY_INSTANT, CaptureSpec, CashFlows, Costs, Insolvency, ReturnExtractor, run_captured
)
from tests.integration.harness import context_factory, scripted_run

plan = {2.0 + i: Decimal("10") if i % 2 == 0 else Decimal("-10") for i in range(40)}
mids = [Decimal("100") + Decimal(i % 5) for i in range(42)]
run = scripted_run(plan, mids, sys.argv[1], sys.argv[2])
spec = CaptureSpec(
    ReturnExtractor(EVERY_INSTANT, Costs.NET, CashFlows.INCLUDED, "USD", Insolvency.REFUSE), True
)
BacktestEngine.run(*run, context_factory)  # every import done
events = collections.Counter()
sys.addaudithook(lambda event, args: events.update([event]))
seen = []
for _ in range(2):
    captured = run_captured(*run, context_factory, capture=spec)
    seen.append(dict(events))
    events.clear()
print(json.dumps({"seen": seen, "traced": captured.record.traced.order_events}))
"""


def test_a_capture_builds_its_writers_once_and_then_raises_no_audit_event() -> None:
    """A trial worker runs an audit hook on every audit event (TD-131): the capture gives it none.

    Building a kind's writer compiles it and what its fields declare, the first
    time the kind is met. After that a captured run raises none, as an uncaptured
    one does. In a fresh interpreter, because a hook can never be removed.
    """

    done = subprocess.run(
        [
            sys.executable,
            "-c",
            _AUDITED_CAPTURES,
            "5d3c7a10-6f0e-4c8b-9a51-2b7e8f9d4c31",
            "9b2e4f60-1c7d-4e3a-8f25-6d0a1b3c5e77",
        ],
        cwd=Path(__file__).resolve().parents[2],
        capture_output=True,
        text=True,
        check=True,
    )
    outcome = json.loads(done.stdout.strip().splitlines()[-1])
    first, second = outcome["seen"]
    assert outcome["traced"] >= 60
    assert first.keys() == {"compile", "exec"}
    assert second == {}


# --- names, which become text and code --------------------------------------------------


def test_a_kind_is_written_by_its_name_whatever_the_name_holds() -> None:
    awkward = "it's \"{quoted}\" %s \\ é\n''' }}{text_0}"
    kind = make_dataclass("Plain", [("é", str), ("record", float), ("value", Any), ("_x9", int)])
    kind.__name__ = awkward
    empty = make_dataclass("Nothing", [])
    empty.__name__ = awkward
    entries = [kind("text", 1.5, None, 3), kind("{}", -0.0, {"a": 1}, 0), empty()]
    assert capture._payload(entries, [], [], []) == _reference(entries, [], [], [])
    for entry in entries:
        assert capture._payload([], [], [], [entry]) == _reference([], [], [], [entry])


# --- an order's id ----------------------------------------------------------------------


def test_an_order_id_is_written_from_its_text_and_the_text_is_its_uuid() -> None:
    kept = OrderId(UUID(int=0xABCDEF0123456789))
    assert order_text(kept) == str(kept.value)
    fresh = OrderId(UUID(int=0xABCDEF0123456789 + 1))
    for order_id in (kept, fresh, fresh):
        assert capture._WRITERS[OrderId](order_id) == serialize(order_id)
    assert order_text(fresh) == str(fresh.value)


class Tagged(UUID):
    """A UUID that writes itself another way: a subclass is not asked for the kept text."""

    def __str__(self) -> str:
        return "tagged-" + super().__str__()


@pytest.mark.parametrize("held", ['a "text" id', 7, None, 1.5, Decimal("2.0"), Tagged(int=9)])
def test_an_order_id_that_holds_no_uuid_is_written_as_serialize_writes_it(held: Any) -> None:
    order_id = OrderId(held)
    assert capture._WRITERS[OrderId](order_id) == serialize(order_id)
    order_text(order_id)  # a text kept of it changes nothing
    assert capture._WRITERS[OrderId](order_id) == serialize(order_id)


def test_an_order_that_holds_an_id_is_written_with_it() -> None:
    for turn in range(12):
        order = _entry(Order, turn)
        assert capture._WRITERS[Order](order) == serialize(order)
