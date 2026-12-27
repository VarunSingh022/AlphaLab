"""Regression guard: a snapshot must not silently omit a state's field.

``capture`` names each field it projects. That is deliberate -- explicit
projection is what lets a snapshot record ``model_type`` where the state holds an
object, and flatten a keyed index to an array. The cost is that adding a field to
a state and forgetting to add it to its snapshot loses data *silently*: the
round-trip still passes, because ``restore`` reconstructs the field's default and
two defaults compare equal.

These tests fail when that happens. Each names the fields its snapshot
deliberately does not carry, and why, so a new field is a decision rather than an
omission.
"""

import inspect
from collections.abc import Mapping
from dataclasses import fields
from decimal import Decimal
from types import ModuleType
from typing import Any, get_type_hints

import pytest

from alphalab.allocation import snapshot as allocation_snapshot
from alphalab.lifecycle.snapshot import LifecycleSnapshot
from alphalab.lifecycle.state import LifecycleState
from alphalab.oms.snapshot import OMSSnapshot
from alphalab.oms.state import OMSState
from alphalab.persistence.decode import as_str
from alphalab.persistence.serializer import deserialize, serialize
from alphalab.portfolio import snapshot as portfolio_snapshot
from alphalab.portfolio.engine import PortfolioState
from alphalab.portfolio.position import Position
from alphalab.portfolio.snapshot import PortfolioSnapshot
from alphalab.runtime import snapshot as pipeline_snapshot


def _names(cls: type) -> set[str]:
    return {field.name for field in fields(cls)}


# --------------------------------------------------------------------------- #
# Portfolio
# --------------------------------------------------------------------------- #


def test_the_portfolio_snapshot_covers_every_state_field() -> None:
    """``cash`` and ``ledger`` are carried under the names of what they hold."""

    carried = _names(PortfolioSnapshot) | {
        "cash",  # -> balances + reserved + posted
        "ledger",  # -> transactions
        # v4.2.0 (FUT-015): derived from the transactions' settlement metadata
        # and rebuilt from them on restore (settlement.pending_from), never
        # stored apart -- a second copy of a ledger fact could disagree with it.
        "unsettled",
    }
    missing = _names(PortfolioState) - carried

    assert not missing, (
        f"PortfolioState fields absent from PortfolioSnapshot: {sorted(missing)}. "
        "Add them to capture/restore/from_primitives, or state here why they are "
        "deliberately not persisted."
    )


def test_the_position_decoder_reads_every_position_field() -> None:
    """The state-level guard above does not see inside ``positions``.

    ``capture`` projects positions as whole objects, so a new ``Position`` field
    reaches a payload automatically -- and is then silently dropped on the way
    back unless ``_position`` is taught to read it. ``opened_at`` was the first
    field to prove that gap, so the gap is now guarded rather than remembered.
    """

    from alphalab.portfolio.snapshot import _position

    source = inspect.getsource(_position)
    missing = [field.name for field in fields(Position) if f'"{field.name}"' not in source]

    assert not missing, (
        f"Position fields the snapshot decoder does not read: {sorted(missing)}. "
        "Add them to _position, or the round trip will restore a default."
    )


def test_the_portfolio_snapshot_carries_nothing_the_state_does_not_have() -> None:
    derived = {"balances", "reserved", "posted", "transactions", "schema_version"}
    unexpected = _names(PortfolioSnapshot) - _names(PortfolioState) - derived

    assert not unexpected, f"PortfolioSnapshot invents: {sorted(unexpected)}"


# --------------------------------------------------------------------------- #
# Lifecycle
# --------------------------------------------------------------------------- #


def test_the_lifecycle_snapshot_covers_every_state_field() -> None:
    """Each registry flattens to the arrays and indexes that reconstruct it."""

    carried = _names(LifecycleSnapshot) | {
        "experiments",  # -> runs
        "models",  # -> model_versions + model_promotions + production + production_line
        "strategies",  # -> strategy_versions + strategy_promotions
        "deployments",  # -> release_packages + deployments (environments is rebuilt)
    }
    missing = _names(LifecycleState) - carried

    assert not missing, (
        f"LifecycleState fields absent from LifecycleSnapshot: {sorted(missing)}. "
        "Add them to capture/restore/from_primitives, or state here why they are "
        "deliberately not persisted."
    )


def test_the_lifecycle_snapshot_records_the_model_type_it_cannot_carry() -> None:
    """The one field a lifecycle snapshot deliberately drops, and its stand-in."""

    from alphalab.lifecycle.snapshot import ModelVersionRecord
    from alphalab.model_registry.registry import ModelVersion

    record = _names(ModelVersionRecord)
    assert "model" not in record, "an arbitrary object has no deterministic JSON form"
    assert "model_type" in record, "dropping the object without recording what it was"
    assert _names(ModelVersion) - record == {"model"}


# --------------------------------------------------------------------------- #
# OMS -- the precedent this pattern came from
# --------------------------------------------------------------------------- #


def test_the_oms_snapshot_covers_every_state_field() -> None:
    carried = _names(OMSSnapshot) | {
        "orders",  # the book -> orders array; its indices are rebuilt by restore
        "working_by_asset",  # active_orders by asset: derived, rebuilt by restore
    }
    missing = _names(OMSState) - carried

    assert not missing, f"OMSState fields absent from OMSSnapshot: {sorted(missing)}"


# --------------------------------------------------------------------------- #
# Events
# --------------------------------------------------------------------------- #

#: A value of each type an event's own fields are declared as. A field of any
#: other type is a value with a decoder of its own (an order request, a quote).
SAMPLES: Mapping[Any, Any] = {
    Decimal: Decimal("1.50"),
    Decimal | None: Decimal("2.50"),
    float: 2.0,
    int: 3,
    str: "text",
    tuple[str, ...]: ("one", "two"),
}


@pytest.mark.parametrize(
    ("module", "events", "decoders"),
    [
        (pipeline_snapshot, "_MARKET_EVENTS", "_MARKET_FIELDS"),
        (pipeline_snapshot, "_STRATEGY_EVENTS", "_STRATEGY_FIELDS"),
        (pipeline_snapshot, "_RISK_EVENTS", "_RISK_FIELDS"),
        (pipeline_snapshot, "_EXECUTION_EVENTS", "_EXECUTION_FIELDS"),
        (pipeline_snapshot, "_ANALYTICS_EVENTS", "_ANALYTICS_FIELDS"),
        (portfolio_snapshot, "_EVENT_TYPES", "_EVENT_FIELD_DECODERS"),
        (allocation_snapshot, "_EVENT_TYPES", "_EVENT_FIELD_DECODERS"),
    ],
    ids=["market", "strategy", "risk", "execution", "analytics", "portfolio", "allocation"],
)
def test_an_events_field_is_read_back_as_the_type_it_declares(
    module: ModuleType, events: str, decoders: str
) -> None:
    """A field no decoder is named for is read as text.

    So an amount added to an event and to no table comes back as a string: equal
    to nothing it should equal, and refused by nothing until it is added to.
    """

    table: Mapping[str, type] = getattr(module, events)
    readers: Mapping[str, Any] = getattr(module, decoders)
    read = 0
    for name, event in table.items():
        hints = get_type_hints(event)
        for field in fields(event):
            if field.name in pipeline_snapshot._NOT_KEPT_OF_AN_EVENT:
                # A strategy's to read when it is handed the event, and written nowhere
                # (ADR-0100): so it is no part of what makes two events equal either.
                assert hasattr(event, "__serializable__") and not field.compare, field.name
                continue
            if hints[field.name] not in SAMPLES:
                assert field.name in readers, f"{name}.{field.name} has no decoder"
                continue
            sample = SAMPLES[hints[field.name]]
            written = deserialize(serialize({"value": sample}))["value"]
            value = readers.get(field.name, as_str)(written, f"{name}.{field.name}")
            assert (type(value), value) == (type(sample), sample), f"{name}.{field.name}"
            read += 1
    assert read
