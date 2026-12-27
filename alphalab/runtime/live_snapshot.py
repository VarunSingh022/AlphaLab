"""The live-run envelope: a run snapshot and the venue binding beside it.

A live run is durable when **both halves** of it are. The run half has been
since v2.13 -- :mod:`alphalab.runtime.run_snapshot` over
:data:`~alphalab.runtime.run_snapshot.RUN_SNAPSHOT_SCHEMA`. The venue half
arrives in v2.16 as :mod:`alphalab.broker.snapshot`. This module is the envelope
that keeps them together, because keeping them apart is the failure:

* restore the run without the mapping and the restart re-sends every working
  order to a venue that already holds it;
* restore the mapping without the run and nothing knows which OMS order a
  returning fill belongs to.

**Two schema constants, not one, and the nesting is deliberate.**
:data:`LIVE_SNAPSHOT_SCHEMA` versions the *pairing*;
``RUN_SNAPSHOT_SCHEMA`` and ``BROKER_SNAPSHOT_SCHEMA`` version their own halves
and are unmoved by this module. That is the shape ADR-0030 decision 6 chose when
it put ``PIPELINE_SNAPSHOT_SCHEMA`` inside the run envelope rather than merging
them: a backtest payload written by this build is byte-identical to one written
before it, because the run envelope did not change. Adding broker fields to
``RunState`` instead would have moved a schema every driver shares in order to
serve the one driver that needs it.

What AlphaLab asked the venue, and what an algorithm sent
---------------------------------------------------------

Since schema 2 (v3.11) the envelope carries the run's request ledger
(:attr:`~alphalab.runtime.live.LiveRunState.requests`): every cancel and
amendment issued, in issue order. It is AlphaLab's record of what it asked --
not the venue's state, so it is not in the broker half -- and it is what tells a
retried request from a new one, which a restart must not forget.

The execution-algorithm bindings
(:attr:`~alphalab.runtime.live.LiveRunState.children`) are deliberately *not*
carried: every child handle names its parent and every mirror order records the
OMS order it represents, so :meth:`~alphalab.runtime.broker_routing.ChildOrderBindings.from_mirror`
rebuilds them exactly, in binding order, from the broker half. Carrying them too
would give one fact two homes -- the reason ``routed`` and ``settled`` are not
carried either.

========  =======  ==============================================================
Version   Release  What changed
========  =======  ==============================================================
1         v2.16    The run and broker halves, and the routing configuration.
2         v3.11    ``requests``: every cancel and amendment issued (ledger
                   BRK-003). Version 1 kept its ledger outside the envelope and
                   recorded none, so the upgrade records none.
3         v4.2     ``instruments_digest``: the registry the run held (FUT-041).
4         v4.4     A request's instant may count whole nanoseconds (ADR-0092), and
                   ``inputs_reached`` says how far a session that takes timed
                   inputs has been told them (ADR-0095). Written by a session that
                   needs either; every other is written at version 3.
========  =======  ==============================================================

What a restore does not do
--------------------------

It does not reconnect, and it does not reconcile. The restored
:class:`~alphalab.broker.state.BrokerState` is *what AlphaLab believed* when it
stopped; what the venue actually holds is a question only
:func:`~alphalab.broker.reconciliation.reconcile` against a fresh fetch answers.
A restore that silently reconnected would make the first health check report a
connection this process never opened.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, fields
from decimal import Decimal, InvalidOperation
from typing import Any, Final, Literal

from alphalab.broker.exceptions import BrokerValidationError
from alphalab.broker.requests import CancelRequest, ModifyRequest, RequestLedger
from alphalab.broker.snapshot import (
    BrokerSnapshot,
)
from alphalab.broker.snapshot import (
    capture as capture_broker,
)
from alphalab.broker.snapshot import (
    from_primitives as broker_from_primitives,
)
from alphalab.broker.snapshot import (
    restore as restore_broker,
)
from alphalab.common.instant import decoded_instant, holds_whole_nanoseconds
from alphalab.core.enums import OrderType
from alphalab.persistence.decode import as_mapping, as_sequence, require
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.persistence.upgrade import (
    SchemaHistory,
    SchemaStep,
    require_written_version,
    whole_nanoseconds_step,
)
from alphalab.runtime.broker_routing import ChildOrderBindings, RoutingConfig
from alphalab.runtime.inputs import InputsReached
from alphalab.runtime.live import LiveRunState
from alphalab.runtime.run_snapshot import (
    RunObjects,
    RunSnapshot,
)
from alphalab.runtime.run_snapshot import (
    capture as capture_run,
)
from alphalab.runtime.run_snapshot import (
    from_primitives as run_from_primitives,
)
from alphalab.runtime.run_snapshot import (
    restore as restore_run,
)

__all__ = [
    "LIVE_SCHEMA_HISTORY",
    "LIVE_SNAPSHOT_SCHEMA",
    "IssuedRequestRecord",
    "LiveRunSnapshot",
    "capture",
    "from_primitives",
    "restore",
]

#: Schema version of the *pairing*. The two halves carry their own; see the
#: module docstring for why they are nested rather than merged. Version 2
#: (v3.11) carries the request ledger. Version 3 (phase 6, ledger FUT-041)
#: records the digest of the instrument registry the run held. Version 4 (v4.4)
#: may state when a request was issued as a count of whole nanoseconds (ADR-0092),
#: and says how far a session that takes timed inputs has been told them
#: (ADR-0095). It is written only for a pairing holding either: every other is
#: written at version 3, byte for byte (:data:`_NEITHER`), whatever its halves are.
LIVE_SNAPSHOT_SCHEMA: Final = 4

#: The version a pairing that needs nothing version 4 records is written at.
_NEITHER: Final = 3

_SUBSYSTEM: Final = "live run"


@dataclass(frozen=True, slots=True)
class IssuedRequestRecord:
    """One issued cancel or amendment, tagged so it reads back as its own type."""

    kind: Literal["cancel", "modify"]
    request: CancelRequest | ModifyRequest


@dataclass(frozen=True, slots=True)
class LiveRunSnapshot:
    """Complete, JSON-serializable projection of a :class:`LiveRunState`.

    ``routed`` and ``settled`` -- the aggregate's own observability logs -- are
    **not** carried. Every fact in them is derivable from the two halves that
    are: the mapping says which orders reached the venue, and
    ``BrokerState.executions`` plus the reconciliation log say what every
    returning fill turned out to be. Carrying them again would give one fact two
    homes that could disagree after a restore, which is the defect
    ``source_id`` was consolidated to remove in v2.14.
    """

    run: RunSnapshot
    broker: BrokerSnapshot
    venue: str
    currency: str
    order_type: OrderType
    #: Every cancel and amendment the run issued, in issue order. See the
    #: module docstring.
    requests: tuple[IssuedRequestRecord, ...] = ()
    #: The OMS orders held for an execution algorithm, sorted (ledger LIV-001):
    #: a restored run that forgot one would send it whole.
    held: tuple[str, ...] = ()
    #: The digest of the instrument registry the run held, or ``None`` -- for a
    #: run that held none, or a payload of schema 2, which recorded none (phase
    #: 6, ledger FUT-041). Not part of any ``result_id``.
    instruments_digest: str | None = None
    schema_version: int = _NEITHER
    #: How far the session had been told its timed inputs (v4.4, ADR-0095), or ``None``
    #: for one that takes none, which writes no such key.
    inputs_reached: InputsReached | None = None

    def __serializable__(self) -> dict[str, Any]:
        """Every field, ``inputs_reached`` only when the session takes timed inputs."""

        written = {item.name: getattr(self, item.name) for item in fields(self)}
        if self.inputs_reached is None:
            del written["inputs_reached"]
        return written


def _version(requests: Any, inputs_reached: InputsReached | None) -> int:
    """The version a pairing is written at: the earliest that can say what it holds (ADR-0060)."""

    if inputs_reached is not None or holds_whole_nanoseconds(requests):
        return LIVE_SNAPSHOT_SCHEMA
    return _NEITHER


def _record(request: CancelRequest | ModifyRequest) -> IssuedRequestRecord:
    if isinstance(request, CancelRequest):
        return IssuedRequestRecord("cancel", request)
    return IssuedRequestRecord("modify", request)


def capture(state: LiveRunState) -> LiveRunSnapshot:
    """Project ``state`` into its complete serializable snapshot.

    The mapping and the reconciliation log are passed to the broker capture
    explicitly, because a live run without them is the restart that duplicates
    orders. See :func:`alphalab.broker.snapshot.capture`.
    """

    requests = tuple(_record(request) for request in state.requests.issued.values())
    return LiveRunSnapshot(
        run=capture_run(state.run),
        broker=capture_broker(state.broker, state.mapping, state.reconciliation),
        venue=state.routing.venue,
        currency=state.routing.currency,
        order_type=state.routing.order_type,
        requests=requests,
        held=tuple(sorted(state.held)),
        instruments_digest=_held_digest(state.run),
        schema_version=_version(requests, state.inputs_reached),
        inputs_reached=state.inputs_reached,
    )


def _held_digest(run: Any) -> str | None:
    """The digest of the registry ``run`` holds, or ``None`` if it holds none (FUT-041)."""

    from alphalab.instrument.snapshot import registry_digest

    registry = run.config.pipeline.instruments
    return None if registry is None else registry_digest(registry)


def _ledger(records: Iterable[IssuedRequestRecord]) -> RequestLedger:
    """The ledger the records were issued into, rebuilt in issue order.

    The per-order latest attempt and revision are derived rather than carried:
    the ledger only ever issues a number at or above the latest one, so the
    latest is the highest issued.

    Raises:
        StateDecodeError: If one request appears twice. The ledger is keyed by
            request identity, so the payload did not come from one.
    """

    ledger = RequestLedger()
    for record in records:
        request = record.request
        request_id = request.request_id
        if request_id in ledger.issued:
            raise StateDecodeError(
                f"live run snapshot issues request {request_id} twice; a ledger holds each "
                "request once."
            )
        issued = ledger.issued.set(request_id, request)
        order = request.broker_order_id
        if isinstance(request, CancelRequest):
            latest = ledger.latest_cancel.get(order)
            if latest is None or request.attempt > latest[0]:
                ledger = RequestLedger(
                    issued,
                    ledger.latest_cancel.set(order, (request.attempt, request_id)),
                    ledger.latest_revision,
                )
            else:
                ledger = RequestLedger(issued, ledger.latest_cancel, ledger.latest_revision)
        else:
            latest = ledger.latest_revision.get(order)
            if latest is None or request.revision > latest[0]:
                ledger = RequestLedger(
                    issued,
                    ledger.latest_cancel,
                    ledger.latest_revision.set(order, (request.revision, request_id)),
                )
            else:
                ledger = RequestLedger(issued, ledger.latest_cancel, ledger.latest_revision)
    return ledger


def restore(
    snapshot: LiveRunSnapshot, objects: RunObjects, *, registry_changed: bool = False
) -> LiveRunState:
    """Rebuild the live run a snapshot was captured from.

    The instrument registry supplied is held to the terms the payload recorded
    (FUT-041) and refused if they differ -- unless ``registry_changed``
    declares that the host updated its reference data between sessions: a live
    run may continue under new terms, as a historical replay may not, but only
    when the change is the caller's statement rather than the restore's
    silence. Its next capture records the new terms.

    ``objects`` carries the live objects no payload can hold -- strategy
    instances, the sizing model, the simulator, the instrument registry, the
    fill policy. **The broker adapter is not among them**: it is supplied to
    each :class:`~alphalab.runtime.live.LiveSession` call, not held in state, so
    a restored run takes whichever adapter the new process constructs.

    Returns:
        The reconstructed live run, with its request ledger and -- rebuilt from
        the mirror -- its execution-algorithm bindings. Nothing is connected and
        nothing is reconciled; continuing is
        :meth:`~alphalab.runtime.live.LiveSession.resume` plus
        :meth:`~alphalab.runtime.live.LiveSession.connect`.
    """

    broker_state, mapping, log = restore_broker(snapshot.broker)
    return LiveRunState(
        run=restore_run(
            snapshot.run,
            objects,
            instruments_digest=None if registry_changed else snapshot.instruments_digest,
        ),
        broker=broker_state,
        mapping=mapping,
        reconciliation=log,
        routing=RoutingConfig(
            venue=snapshot.venue,
            currency=snapshot.currency,
            order_type=snapshot.order_type,
        ),
        children=ChildOrderBindings.from_mirror(broker_state),
        requests=_ledger(snapshot.requests),
        held=frozenset(snapshot.held),
        inputs_reached=snapshot.inputs_reached,
    )


def _order_type(value: Any) -> OrderType:
    """Decode an ``OrderType``, which is a ``StrEnum`` and serializes by value.

    Both shapes are read -- ``"market"`` as ``alphalab.persistence.serialize``
    writes it, and ``"MARKET"`` as a hand-written payload would -- and anything
    else is refused rather than defaulted to ``MARKET``. Routing an order as the
    wrong type is a real instruction to a real venue.
    """

    raw = str(value)
    member = OrderType.__members__.get(raw)
    if member is not None:
        return member
    try:
        return OrderType(raw)
    except ValueError:
        raise StateDecodeError(
            f"live run snapshot order_type {value!r} is not an OrderType. "
            f"Known: {sorted(OrderType.__members__)}"
        ) from None


def _decimal(value: Any, field_name: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, str | int):
        raise StateDecodeError(f"live run snapshot {field_name} is not a decimal: {value!r}")
    try:
        return Decimal(value)
    except (InvalidOperation, ValueError):
        raise StateDecodeError(
            f"live run snapshot {field_name} is not a decimal: {value!r}"
        ) from None


def _integer(value: object, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise StateDecodeError(f"live run snapshot {field_name} is not an integer: {value!r}")
    return value


def _instant(value: Any, field_name: str) -> float:
    instant = decoded_instant(value)
    if instant is None:
        raise StateDecodeError(f"live run snapshot {field_name} is not an instant: {value!r}")
    return instant


def _request_record(entry: Any) -> IssuedRequestRecord:
    record = as_mapping(entry, "request")
    kind = require(record, "kind")
    data = as_mapping(require(record, "request"), "request")
    try:
        if kind == "cancel":
            return IssuedRequestRecord(
                "cancel",
                CancelRequest(
                    broker_order_id=str(require(data, "broker_order_id")),
                    attempt=_integer(require(data, "attempt"), "request.attempt"),
                    requested_at=_instant(require(data, "requested_at"), "request.requested_at"),
                ),
            )
        if kind == "modify":
            return IssuedRequestRecord(
                "modify",
                ModifyRequest(
                    broker_order_id=str(require(data, "broker_order_id")),
                    revision=_integer(require(data, "revision"), "request.revision"),
                    quantity=_decimal(require(data, "quantity"), "request.quantity"),
                    price=_decimal(require(data, "price"), "request.price"),
                    requested_at=_instant(require(data, "requested_at"), "request.requested_at"),
                ),
            )
    except BrokerValidationError as exc:
        raise StateDecodeError(f"live run snapshot holds an invalid request: {exc}") from exc
    raise StateDecodeError(
        f"live run snapshot request kind {kind!r} is neither 'cancel' nor 'modify'."
    )


def _requests(payload: Mapping[str, Any]) -> tuple[IssuedRequestRecord, ...]:
    records = tuple(
        _request_record(entry) for entry in as_sequence(require(payload, "requests"), "requests")
    )
    _ledger(records)  # refuses a request issued twice, here rather than at restore
    return records


def _held(payload: Mapping[str, Any]) -> tuple[str, ...]:
    entries = as_sequence(require(payload, "held"), "held")
    if any(not isinstance(entry, str) for entry in entries):
        raise StateDecodeError("live run snapshot 'held' must list OMS order ids as strings.")
    held = tuple(entries)
    if len(set(held)) != len(held):
        raise StateDecodeError("live run snapshot holds an order for an algorithm twice.")
    return held


def _v1_to_v2(payload: dict[str, Any]) -> dict[str, Any]:
    """Version 2 carries the request ledger and the held orders; version 1 had neither."""

    return {**payload, "requests": [], "held": []}


def _v2_to_v3(payload: dict[str, Any]) -> dict[str, Any]:
    """A version-2 live payload recorded no digest of its registry."""

    return {**payload, "instruments_digest": None}


#: How every live run payload a release has written is read by this one. See
#: :mod:`alphalab.persistence.upgrade`.
LIVE_SCHEMA_HISTORY = SchemaHistory(
    _SUBSYSTEM,
    LIVE_SNAPSHOT_SCHEMA,
    (
        SchemaStep(
            1,
            "version 2 carries every cancel and amendment the run issued, and the orders held "
            "for an execution algorithm; version 1 kept its ledger outside the envelope and "
            "recorded neither",
            upgrade=_v1_to_v2,
            adds=("requests", "held"),
        ),
        SchemaStep(
            2,
            "version 3 records the digest of the instrument registry the run held; a "
            "version-2 payload recorded none, and one it held is checked by type alone",
            upgrade=_v2_to_v3,
            adds=("instruments_digest",),
        ),
        whole_nanoseconds_step(3),
    ),
)


def from_primitives(payload: Mapping[str, Any]) -> LiveRunSnapshot:
    """Decode a JSON-decoded payload back into :class:`LiveRunSnapshot`.

    Each half is decoded by its own module, so each checks its own schema
    version and produces its own message. A payload whose halves were written by
    different builds is refused by whichever half disagrees first.

    Raises:
        StateDecodeError: If the envelope declares a version this build does not
            read, is missing a field, names an order type that does not exist, or
            holds a request that is malformed or issued twice.
    """

    payload = as_mapping(payload, _SUBSYSTEM)
    payload, version = LIVE_SCHEMA_HISTORY.read(payload)
    requests = _requests(payload)
    reached = _inputs_reached(payload["inputs_reached"]) if "inputs_reached" in payload else None
    written = _version(requests, reached)
    require_written_version(
        _SUBSYSTEM,
        version,
        written,
        current=LIVE_SNAPSHOT_SCHEMA,
        earliest=_NEITHER,
        counted=holds_whole_nanoseconds((requests, reached)),
    )

    return LiveRunSnapshot(
        run=run_from_primitives(as_mapping(require(payload, "run"), "run")),
        broker=broker_from_primitives(as_mapping(require(payload, "broker"), "broker")),
        venue=str(require(payload, "venue")),
        currency=str(require(payload, "currency")),
        order_type=_order_type(require(payload, "order_type")),
        requests=requests,
        held=_held(payload),
        instruments_digest=_optional_digest(require(payload, "instruments_digest")),
        schema_version=written,
        inputs_reached=reached,
    )


def _inputs_reached(value: Any) -> InputsReached:
    """How far the session was told its inputs; one that takes none does not say."""

    record = as_mapping(value, "inputs_reached")
    through = require(record, "through")
    if not isinstance(through, bool):
        raise StateDecodeError(
            f"live run snapshot inputs_reached.through is not true or false: {through!r}"
        )
    return InputsReached(_instant(require(record, "at"), "inputs_reached.at"), through)


def _optional_digest(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise StateDecodeError(f"instruments_digest is a string or null, got {value!r}.")
    return value
