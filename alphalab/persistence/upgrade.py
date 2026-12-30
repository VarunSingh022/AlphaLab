"""Versioned schema upgrades: how a payload an older build wrote is read by this one.

Why this exists
---------------
Until v3.10 every snapshot subsystem read exactly the schema version its build
wrote, and :func:`~alphalab.persistence.decode.require_schema_version` said so:
"There is no migration path; read it with the build that wrote it." That was a
defensible rule while the schemas were young and every change was a decision
someone made in the same release. It stops being one for a library meant to be
frozen and used for years: the first fix that needs a new durable field would
make every earlier payload unreadable, which is a strong incentive not to make
the fix.

The rule now
------------
A subsystem declares a :class:`SchemaHistory`: its current version and one
:class:`SchemaStep` per earlier version, each taking a payload from version
``n`` to ``n + 1``. Steps are

* **explicit** -- one function per step, written and reviewed like any other
  code, with a sentence saying what changed;
* **pure** -- a step receives plain JSON primitives and returns new ones; it
  reads no clock, no registry and no global state. It is given a deep copy,
  which it may edit in place, unless it declares that it modifies nothing it is
  given (``in_place=False``): a chain of such steps reads a payload without
  copying it whole;
* **composable** -- a version-1 payload read by a version-4 build passes through
  steps 1->2, 2->3 and 3->4 in order, and nothing else;
* **honest** -- a step supplies a value only when it is what the older payload
  already meant (a field its writer could not have had, whose absence *is* the
  value). When no honest value exists the step **refuses**, with
  :class:`SchemaUpgradeRefused` saying why, rather than inventing one. A step
  that must leave a recorded fact behind -- because the newer schema has no way
  to state it -- warns with :class:`SchemaUpgradeWarning`, naming what was not
  carried and why.

Upgrades run **before** typed decoding, on primitives, so a subsystem's decoder
only ever reads its current schema. Every historical version is kept readable
by golden payloads in ``tests/fixtures/snapshots``, written by the release that
wrote the version.

This is the replacement for the "No migration framework" boundary the roadmap
held until v3.10 (ledger items PER-001 and BDY-007).
"""

from __future__ import annotations

import copy
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from alphalab.common.instant import restated
from alphalab.persistence.exceptions import StateDecodeError

__all__ = [
    "SchemaHistory",
    "SchemaStep",
    "SchemaUpgradeRefused",
    "SchemaUpgradeWarning",
    "declared_version",
    "require_written_version",
    "whole_nanoseconds_step",
]

#: What an upgrade step does: a payload at version ``n`` in, version ``n + 1`` out.
Upgrade = Callable[[dict[str, Any]], dict[str, Any]]


class SchemaUpgradeRefused(StateDecodeError):
    """A payload's version is known, and no honest upgrade from it exists."""


class SchemaUpgradeWarning(UserWarning):
    """An upgrade could not carry a recorded fact into the newer schema.

    Raised as a warning rather than an error because the payload *is* readable
    and the newer state *is* what the older run did -- the classic case is a
    limit the older build accepted and never enforced -- but the fact that it
    was stated is not preserved, and the reader must be told.
    """


def declared_version(payload: Mapping[str, Any], subsystem: str) -> int:
    """The payload's ``schema_version``, or raise naming what is wrong with it."""

    if "schema_version" not in payload:
        raise StateDecodeError(f"{subsystem} snapshot payload is missing 'schema_version'")
    version = payload["schema_version"]
    if not isinstance(version, int) or isinstance(version, bool):
        raise StateDecodeError(
            f"{subsystem} snapshot schema_version is not an integer: {version!r}"
        )
    return version


@dataclass(frozen=True, slots=True)
class SchemaStep:
    """One step of a subsystem's schema history: version ``from_version`` to the next.

    Attributes:
        from_version: The version this step reads.
        change: What the next version changed, in one sentence.
        upgrade: The pure function performing the step, or ``None`` when no
            honest upgrade exists.
        refusal: Why a payload at ``from_version`` cannot be upgraded. Required
            exactly when ``upgrade`` is ``None``.
        in_place: Whether ``upgrade`` may modify the mapping it is given,
            nested values included, and so must be given a deep copy -- as any
            step could until v4.4. ``False`` declares a step that builds a new
            mapping and modifies nothing it reads.
        adds: The fields the next version has and ``from_version`` had no word for
            (v4.4, V44-F75). A payload that declares ``from_version`` and holds one
            was altered, and is refused: the step would write what an older state
            had of it, which is nothing, over what is there. A field inside another
            is written ``config.retention``, and one of each item of a list
            ``instruments[].terms``.
    """

    from_version: int
    change: str
    upgrade: Upgrade | None = None
    refusal: str | None = None
    in_place: bool = True
    adds: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if (self.upgrade is None) == (self.refusal is None):
            raise ValueError(
                f"Schema step from version {self.from_version} must have exactly one of an "
                "upgrade function and a refusal reason."
            )
        if not self.change.strip():
            raise ValueError(f"Schema step from version {self.from_version} states no change.")

    @property
    def to_version(self) -> int:
        """The version this step writes."""

        return self.from_version + 1


#: What reading a field that is not there, or not what it was, raises.
_MISSHAPEN: Final = (KeyError, TypeError, AttributeError, ValueError, IndexError)


@dataclass(frozen=True, slots=True)
class SchemaHistory:
    """Every schema version a subsystem has written, and how to read each.

    Attributes:
        subsystem: Named in every refusal.
        current: The version this build writes and its decoder reads.
        steps: One step per version from :attr:`first_version` up to
            ``current - 1``, in order.
        first_version: The earliest version any release wrote.

    Raises:
        ValueError: If the steps do not cover every earlier version exactly
            once, in order.
    """

    subsystem: str
    current: int
    steps: tuple[SchemaStep, ...] = ()
    first_version: int = 1

    def __post_init__(self) -> None:
        expected = list(range(self.first_version, self.current))
        found = [step.from_version for step in self.steps]
        if found != expected:
            raise ValueError(
                f"The {self.subsystem} schema history must have one step for each of "
                f"versions {expected}, in order; it has {found}."
            )

    @property
    def readable(self) -> tuple[int, ...]:
        """Every version a payload may declare and still be read (or refused honestly)."""

        return tuple(range(self.first_version, self.current + 1))

    def read(self, payload: Mapping[str, Any]) -> tuple[Mapping[str, Any], int]:
        """``payload`` brought to :attr:`current`, and the version it declared.

        For a decoder whose reading of one field depends on where the payload
        started -- the pipeline's strategy records, where a version-1 payload's
        silence means "never asked" and a later one's means "malformed".
        """

        return self.upgrade(payload), declared_version(payload, self.subsystem)

    def upgrade(self, payload: Mapping[str, Any]) -> Mapping[str, Any]:
        """``payload`` brought to :attr:`current`, or raise.

        A payload already at :attr:`current` is returned as it is. Anything
        older is passed through each step in order, and the input is never
        modified: it is deep-copied first, unless every step on its way declares
        that it modifies nothing it is given, when a copy of its top level takes
        the versions each step stamps.

        Raises:
            StateDecodeError: If the payload declares no version, a non-integer
                one, or one outside :attr:`readable`; or if it is not the shape
                the version it declares was written in.
            SchemaUpgradeRefused: If a step on the way has no honest upgrade.
        """

        version = declared_version(payload, self.subsystem)
        if version == self.current:
            return payload
        if version not in self.readable:
            known = ", ".join(str(item) for item in self.readable)
            raise StateDecodeError(
                f"{self.subsystem} snapshot declares schema version {version}, and this build "
                f"reads versions {known}. A version newer than this build is read by the "
                "build that wrote it; one older than the first release that wrote this "
                "subsystem never existed."
            )

        remaining = self.steps[version - self.first_version :]
        # A payload written below the current version because nothing in it
        # needs the current one (v4.4, D-01; a pipeline's since v4.3's M8) passes
        # only through steps that copy what they change: copying it whole first
        # cost more than decoding it (V44-F12).
        data: dict[str, Any] = (
            dict(payload)
            if all(not step.in_place for step in remaining)
            else copy.deepcopy(dict(payload))
        )
        for step in remaining:
            if step.upgrade is None:
                raise SchemaUpgradeRefused(
                    f"{self.subsystem} snapshot schema version {step.from_version} cannot be "
                    f"upgraded to {step.to_version} ({step.change}): {step.refusal}"
                )
            held = next((name for name in step.adds if _holds(data, name.split("."))), None)
            if held is not None:
                raise StateDecodeError(
                    f"{self.subsystem} snapshot declares schema version {version} and holds "
                    f"{held}, which no payload before version {step.to_version} does."
                )
            try:
                data = step.upgrade(data)
            except _MISSHAPEN as error:
                # A step reads what its version always wrote. A field that is
                # not there, or not what it was, says the payload is damaged.
                raise StateDecodeError(
                    f"{self.subsystem} snapshot declares schema version {version} and is not a "
                    f"payload of version {step.from_version}: {type(error).__name__}: {error}"
                ) from error
            data["schema_version"] = step.to_version
        return data


def _holds(value: Any, path: Sequence[str]) -> bool:
    """Whether ``value`` has the field ``path`` leads to, or any item on the way there has."""

    name, *rest = path
    each = name.endswith("[]")
    name = name.removesuffix("[]")
    if not isinstance(value, Mapping) or name not in value:
        return False
    if not rest:
        return True
    found = value[name]
    items = found if each and isinstance(found, Sequence) else (found,)
    return any(_holds(item, rest) for item in items)


def whole_nanoseconds_step(from_version: int) -> SchemaStep:
    """The step to the version that may state an instant in whole nanoseconds (v4.4, ADR-0092).

    A subsystem writes that version when, and only when, an instant it holds
    counts nanoseconds, so everything else is written as it was. Reading an older
    payload changes nothing: its instants are decimal seconds and stay so. What
    makes them anything else is
    :func:`~alphalab.persistence.migrate.to_whole_nanoseconds`, which a caller
    asks for by name.
    """

    return SchemaStep(
        from_version,
        f"version {from_version + 1} may state an instant as a count of whole nanoseconds, and is "
        "written only when it holds one; every instant of an earlier payload is decimal seconds, "
        "which is what it stays",
        upgrade=lambda payload: payload,
        in_place=False,
    )


def require_written_version(
    subsystem: str,
    declared: int | None,
    written: int,
    *,
    current: int,
    earliest: int,
    counted: bool,
    subject: str = "what it holds",
    merged: bool = False,
    counts_from: int | None = None,
) -> None:
    """Refuse a payload that declares a version other than the one it is written at.

    One state has one payload: a subsystem writes its newest version when, and
    only when, something it holds needs it, and a reader holds a payload to that
    in both directions. No release wrote one that says otherwise, so one that
    turns up was altered.

    Args:
        subsystem: What the message names.
        declared: The version the payload declared; ``None`` if it declared none.
        written: The version a capture of what was decoded is written at.
        current: The subsystem's newest version, and the only one that states an
            instant as a count of whole nanoseconds (v4.4, ADR-0092), unless
            ``counts_from`` says an earlier one does.
        earliest: The oldest version a capture still writes. A payload older than
            that was upgraded on its way here, and is held to the count rule alone.
        counted: Whether an instant that was decoded counts nanoseconds.
        subject: What decided ``written``, as the message says it.
        merged: Whether the payload was put together from a chain of checkpoints.
            It declares the highest version any of them did, and the entry that
            needed it may since have been dropped: declaring more than the rest
            needs is then no alteration.
        counts_from: The first version that states an instant as a count, where the
            subsystem has moved again since (v4.5); ``current`` when it has not.

    Raises:
        StateDecodeError: If the payload declares another version. A payload being
            migrated is held to nothing here: it was, when it was read as written.
    """

    if restated():
        return
    first = current if counts_from is None else counts_from
    if counted and (declared is None or declared < first):
        said = "no schema version" if declared is None else f"schema version {declared}"
        states = f"version {first} states" if first == current else f"versions from {first} state"
        raise StateDecodeError(
            f"{subsystem} snapshot declares {said} and holds an instant counted in whole "
            f"nanoseconds, which only {states}."
        )
    if declared is None or declared < earliest or declared == written:
        return
    if not (merged and declared > written):
        raise StateDecodeError(
            f"{subsystem} snapshot declares schema version {declared}, and {subject} is written "
            f"at version {written}."
        )
