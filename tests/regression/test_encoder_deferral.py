"""The encoder converts a collection's dataclasses as it reaches them (v4.3, TD-115).

A run's digest serializes the run's whole record. Until M11 the encoder's hook
converted the record's root dataclass -- and so, recursively, every dataclass
in it -- before writing its first byte, holding the run converted whole beside
the run. ``encoder_dict`` leaves a plain dataclass that is an item of a list,
tuple or log, or a mapping's value, at any depth, for the encoder, which
converts it when it reaches it. These hold that the text is the same and that
the conversion is deferred; and that the digest's hash, fed in slices, is the
hash of the whole.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass, replace
from decimal import Decimal
from types import MappingProxyType
from typing import Any, NamedTuple

import pytest

from alphalab.backtesting import BacktestEngine, BacktestResult
from alphalab.common.append_log import AppendOnlyLog
from alphalab.common.instant import Instant
from alphalab.common.persistent_map import PersistentMap
from alphalab.common.serialization import dataclass_to_dict, encoder_dict
from alphalab.lifecycle import reproducibility
from alphalab.persistence.serializer import serialize
from alphalab.runtime.run_snapshot import capture
from tests.integration.harness import (
    ScriptedStrategy,
    backtest_config,
    context_factory,
    dataset_of_quotes,
    running_strategy_state,
)


@dataclass(frozen=True, slots=True)
class _Leaf:
    name: str
    amount: Decimal


@dataclass(frozen=True, slots=True)
class _Empty:
    pass


@dataclass(frozen=True, slots=True)
class _Projected:
    a: int

    def __serializable__(self) -> dict[str, Any]:
        return {"projected": self.a, "leaf": _Leaf("in a projection", Decimal("1.5"))}


class _Pair(NamedTuple):
    left: _Leaf
    right: str


@dataclass(frozen=True, slots=True)
class _Branch:
    leaf: _Leaf
    leaves: tuple[_Leaf, ...]
    listed: list[_Leaf]
    log: AppendOnlyLog[_Leaf]
    mapped: dict[str, _Leaf]
    proxied: MappingProxyType[str, _Leaf]
    persistent: PersistentMap[str, _Leaf]
    pair: _Pair
    projected: _Projected
    nested: tuple[tuple[_Leaf, ...], dict[str, list[_Leaf]]]


def _leaf(index: int) -> _Leaf:
    return _Leaf(f"leaf-{index}", Decimal(index) / 4)


def _branch() -> _Branch:
    return _Branch(
        leaf=_leaf(0),
        leaves=(_leaf(1), _leaf(2)),
        listed=[_leaf(3)],
        log=AppendOnlyLog((_leaf(4), _leaf(5))),
        mapped={"b": _leaf(6), "a": _leaf(7)},
        proxied=MappingProxyType({"p": _leaf(8)}),
        persistent=PersistentMap({"q": _leaf(9)}),
        pair=_Pair(_leaf(10), "right"),
        projected=_Projected(11),
        nested=((_leaf(12),), {"deep": [_leaf(13)]}),
    )


@dataclass(frozen=True, slots=True)
class _Root:
    branches: AppendOnlyLog[_Branch]
    label: str


def _root() -> _Root:
    return _Root(AppendOnlyLog((_branch(), _branch())), "root")


def test_the_encoder_writes_the_text_a_whole_conversion_writes() -> None:
    for value in (_leaf(1), _branch(), _root(), [_root(), {"k": _branch()}]):
        assert serialize(value) == serialize(_converted_whole(value))


def _converted_whole(value: Any) -> Any:
    if isinstance(value, list):
        return [_converted_whole(item) for item in value]
    if isinstance(value, dict):
        return {key: _converted_whole(item) for key, item in value.items()}
    return dataclass_to_dict(value)


@dataclass(frozen=True, slots=True)
class _Ceilings:
    """What writes itself, and hands over the mapping it was given."""

    by_name: Mapping[str, Any]

    def __serializable__(self) -> dict[str, Any]:
        return {"by_name": self.by_name}


def test_a_mapping_nobody_may_edit_is_written_as_the_one_it_is_a_view_of() -> None:
    """Wherever the encoder meets one: bare, in a list, or in what a class writes of itself."""

    held = {"b": Decimal("1.50"), "a": {"deep": _leaf(1)}}
    view = MappingProxyType({**held, "a": MappingProxyType(held["a"])})  # type: ignore[arg-type]

    assert serialize(view) == serialize(held)
    assert serialize([view]) == serialize([held])
    assert serialize(_Ceilings(view)) == serialize(_Ceilings(held)) == serialize({"by_name": held})


def test_an_instant_in_such_a_mapping_is_written_whole() -> None:
    at = Instant(nanoseconds=1_700_000_000_123_456_789)

    written = serialize(_Ceilings(MappingProxyType({"at": at})))

    assert written == '{"by_name":{"at":"1700000000123456789ns"}}'


def test_a_run_whose_ceilings_are_read_only_is_the_run_it_was() -> None:
    """v4.3.0 named and saved one. A budget writing itself had made it unnameable (V44-F77)."""

    given = {"FIRST": Decimal("500")}
    plain, frozen = (_budgeted(ceilings) for ceilings in (given, MappingProxyType(given)))

    assert reproducibility.digest_run(frozen) == reproducibility.digest_run(plain)
    assert serialize(capture(frozen.run)) == serialize(capture(plain.run))


def _budgeted(ceilings: Mapping[str, Decimal]) -> BacktestResult:
    config = backtest_config("FIRST")
    budget = replace(config.pipeline.budget, strategy_budgets=ceilings)
    data = dataset_of_quotes("ENCODED", [Decimal("100"), Decimal("101")])
    return BacktestEngine.run(
        replace(config, pipeline=replace(config.pipeline, budget=budget)),
        data,
        running_strategy_state("FIRST", ScriptedStrategy("FIRST", "ENCODED", {})),
        context_factory,
    )


def test_a_collection_s_plain_dataclass_items_are_left_for_the_encoder() -> None:
    branch = _branch()

    converted = encoder_dict(branch)

    assert converted is not None
    # A field holding one dataclass converts now: it is one value, not many;
    # and a Decimal is the text the encoder's hook would write for it.
    assert converted["leaf"] == {"name": "leaf-0", "amount": "0"}
    # A list's, tuple's, log's and mapping's plain dataclass items are left.
    assert all(a is b for a, b in zip(converted["leaves"], branch.leaves, strict=True))
    assert converted["listed"][0] is branch.listed[0]
    assert all(a is b for a, b in zip(converted["log"], branch.log, strict=True))
    assert converted["mapped"]["b"] is branch.mapped["b"]
    assert converted["proxied"]["p"] is branch.proxied["p"]
    assert converted["persistent"]["q"] is branch.persistent["q"]
    assert converted["pair"][0] is branch.pair.left
    assert converted["nested"][0][0] is branch.nested[0][0]
    assert converted["nested"][1]["deep"][0] is branch.nested[1]["deep"][0]
    # A projection converts now, a plain dataclass inside it left as well.
    assert converted["projected"]["projected"] == 11
    assert isinstance(converted["projected"]["leaf"], _Leaf)
    # And a log of branches holds the branches themselves.
    root = _root()
    rooted = encoder_dict(root)
    assert rooted is not None
    assert all(a is b for a, b in zip(rooted["branches"], root.branches, strict=True))


def test_encoder_dict_answers_none_for_what_it_does_not_convert() -> None:
    for value in (_Projected(1), object(), _Leaf, Decimal("1"), "text", AppendOnlyLog(())):
        assert encoder_dict(value) is None
    # And a plain dataclass with no fields is still one.
    assert encoder_dict(_Empty()) == {}


@pytest.mark.parametrize("at_a_time", [1, 2, 3, 7, 1 << 24])
def test_the_digest_hashes_a_record_in_slices_as_one(
    at_a_time: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = '{"a":"é日本😀","b":"' + "x" * 50 + '","c":"\\u00e9 ü"}'
    monkeypatch.setattr(reproducibility, "_HASHED_AT_A_TIME", at_a_time)

    assert reproducibility._sha256(text) == hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert reproducibility._sha256("") == hashlib.sha256(b"").hexdigest()
