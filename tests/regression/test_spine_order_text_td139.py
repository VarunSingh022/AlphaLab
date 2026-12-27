"""An order id's text kept once written; a first working order's set built directly (TD-139).

The pipeline wrote an order's id from its UUID three times an order -- for the
execution instruction, and twice when a terminal order frees what it held --
about 0.4 microseconds each. ``order_text`` writes it once and keeps it on the
id, outside its fields: equality, hashing, ``repr``, pickling and the
serialized forms read ``value`` alone. The OMS started an asset's working set
for each order placed where none was working with ``PersistentSet((order_id,))``;
``PersistentSet._single`` builds the same store directly.
"""

from __future__ import annotations

import copy
import dataclasses
import pickle
import uuid

from alphalab.common.persistent_map import PersistentSet
from alphalab.oms.ids import OrderId, order_text
from alphalab.persistence.serializer import serialize


def test_an_order_ids_text_is_its_uuids() -> None:
    value = uuid.UUID("0f1e2d3c-4b5a-4968-8778-a1b2c3d4e5f6")
    order_id = OrderId(value)
    assert order_text(order_id) == str(value) == "0f1e2d3c-4b5a-4968-8778-a1b2c3d4e5f6"
    assert order_text(order_id) is order_text(order_id), "written once, then kept"


def test_the_kept_text_is_not_part_of_the_id() -> None:
    value = uuid.uuid4()
    written, unwritten = OrderId(value), OrderId(value)
    order_text(written)
    assert written == unwritten and hash(written) == hash(unwritten)
    assert repr(written) == repr(unwritten)
    assert [field.name for field in dataclasses.fields(written)] == ["value"]
    assert serialize(written) == serialize(unwritten)
    assert pickle.dumps(written) == pickle.dumps(unwritten)
    for restored in (
        pickle.loads(pickle.dumps(written)),
        copy.copy(written),
        copy.deepcopy(written),
    ):
        assert restored == written and order_text(restored) == str(value)


def test_an_id_says_that_its_text_is_not_written_yet() -> None:
    """To look for what nothing has set costs as much as writing the text (v4.4, V44-F79)."""

    value = uuid.uuid4()
    order_id = OrderId(value)
    assert order_id._text is None  # type: ignore[attr-defined]
    bare = object.__new__(OrderId)  # one made without its constructor says nothing
    object.__setattr__(bare, "value", value)
    assert not hasattr(bare, "_text")
    assert order_text(bare) == order_text(order_id) == str(value)


def test_each_id_keeps_its_own_text() -> None:
    first, second = OrderId(uuid.uuid4()), OrderId(uuid.uuid4())
    assert order_text(first) == str(first.value)
    assert order_text(second) == str(second.value)
    assert order_text(first) != order_text(second)


def test_a_one_member_set_built_directly_is_the_one_the_constructor_builds() -> None:
    member = OrderId(uuid.uuid4())
    built, direct = PersistentSet((member,)), PersistentSet._single(member)
    assert direct == built and list(direct) == [member] and len(direct) == 1
    assert member in direct and bool(direct)
    for name in ("chains", "keys", "inserted_at", "reinsertions", "live_version", "entries"):
        assert getattr(direct._members._store, name) == getattr(built._members._store, name), name
    assert (direct._members._version, direct._members._size) == (
        built._members._version,
        built._members._size,
    )
    # And it goes on as the constructor's would.
    other = OrderId(uuid.uuid4())
    assert list(direct.add(other)) == list(built.add(other)) == [member, other]
    assert list(direct.discard(member)) == list(built.discard(member)) == []
    assert serialize(direct) == serialize(built)
