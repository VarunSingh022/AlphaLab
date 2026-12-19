"""Three shortcuts on the trading path that change no answer (v4.3, TD-116).

* ``validate_uuid_id`` recognises a UUID's canonical text without parsing it,
  and parses anything else as it always did: it accepts exactly what
  ``uuid.UUID`` accepts.
* ``OMSEngine.submit`` stores the order and records its event in one state,
  where it built two: the state is the one the two steps built, its event's
  identifier the one it drew.
* ``PersistentMap.__contains__`` answers a key never written without a second
  lookup.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest

from alphalab.common.evolve import evolve
from alphalab.common.ids import DeterministicIdSource, use_id_source
from alphalab.common.persistent_map import PersistentMap
from alphalab.core import DomainValidationError, validate_uuid_id
from alphalab.oms import OMSEngine, OMSState, Order, OrderId, OrderStatus, OrderType, Side
from alphalab.oms.events import OrderSubmitted

_CANONICAL = "1b4e28ba-2fa1-41d2-883f-0016d3cca427"

#: What uuid.UUID accepts beyond the canonical text, and what it refuses.
CANDIDATES = (
    _CANONICAL,
    _CANONICAL.upper(),
    "1B4e28ba-2FA1-41d2-883F-0016d3cca427",
    _CANONICAL.replace("-", ""),
    "{" + _CANONICAL + "}",
    "urn:uuid:" + _CANONICAL,
    "1b4e-28ba2fa1-41d2-883f-0016d3cca427",
    "1b4e28ba-2fa1-41d2-883f-0016d3cca42",
    "1b4e28ba-2fa1-41d2-883f-0016d3cca4277",
    "1b4e28ba-2fa1-41d2-883f-0016d3cca42g",
    "1b4e28ba-2fa1-41d2-883f-0016d3cca427\n",
    " " + _CANONICAL,
    # Arabic-Indic digits, which int() reads as decimal digits.
    "\u0661" * 32,
    "not-a-uuid",
    "-",
)


def _uuid_accepts(value: str) -> bool:
    try:
        uuid.UUID(value)
    except ValueError:
        return False
    return True


@pytest.mark.parametrize("value", CANDIDATES)
def test_a_uuid_is_validated_as_uuid_uuid_reads_it(value: str) -> None:
    if _uuid_accepts(value):
        validate_uuid_id(value, "order_id")
    else:
        with pytest.raises(DomainValidationError):
            validate_uuid_id(value, "order_id")


def _order() -> Order:
    return Order(
        order_id=OrderId(uuid.UUID(int=0x116)),
        strategy_id="strategy-116",
        asset_id="AAPL",
        side=Side.BUY,
        order_type=OrderType.LIMIT,
        status=OrderStatus.NEW,
        quantity=Decimal("100"),
        filled_quantity=Decimal("0"),
        remaining_quantity=Decimal("100"),
        limit_price=Decimal("150.00"),
        stop_price=None,
        average_fill_price=Decimal("0"),
        created_at=1.0,
        updated_at=1.0,
    )


def test_a_submission_is_the_state_storing_and_then_recording_built() -> None:
    order = _order()
    with use_id_source(DeterministicIdSource(116)):
        submitted = OMSEngine.submit(OMSState(), order, 1.0)
    with use_id_source(DeterministicIdSource(116)):
        stored = OMSEngine._store(OMSState(), order)
        event = OrderSubmitted(
            event_id=_first_id(116),
            timestamp=1.0,
            order_id=order.order_id,
            order=order,
        )
        two_steps = evolve(
            stored,
            history=stored.history.append(event),
            events=stored.events.append(event),
        )

    assert submitted == two_steps
    assert submitted.events.to_tuple() == two_steps.events.to_tuple()
    assert submitted.history.to_tuple() == two_steps.history.to_tuple()
    assert dict(submitted.working_by_asset) == dict(two_steps.working_by_asset)


def _first_id(seed: int) -> str:
    return DeterministicIdSource(seed)()


def test_a_key_never_written_is_absent_from_every_version() -> None:
    older = PersistentMap({"a": 1})
    newer = older.set("b", 2).delete("a")

    for view in (older, newer):
        assert "never" not in view
    assert "a" in older and "a" not in newer
    assert "b" not in older and "b" in newer
