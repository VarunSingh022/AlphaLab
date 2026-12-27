"""How a payload states an instant, and which of its versions may state a count (v4.4, ADR-0092)."""

from __future__ import annotations

import math
from typing import Any

import pytest

from alphalab.common.instant import Instant, restating
from alphalab.persistence.decode import as_float, as_instant
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.persistence.upgrade import (
    SchemaHistory,
    SchemaStep,
    require_written_version,
    whole_nanoseconds_step,
)

COUNT = 1_766_710_000_123_456_789


# --------------------------------------------------------------------------- #
# One instant
# --------------------------------------------------------------------------- #


def test_a_number_is_decimal_seconds_and_text_is_a_count() -> None:
    read = as_instant(f"{COUNT}ns", "at")
    assert (type(read), read) == (Instant, Instant(nanoseconds=COUNT))
    for number in (1_766_710_000.25, 1_766_710_000, 0, -1.5):
        read = as_instant(number, "at")
        assert (type(read), read) == (float, number)
    # A number is never a count, however large.
    assert as_instant(COUNT, "at") == float(COUNT)


@pytest.mark.parametrize(
    "value", [None, True, "", "1.5", str(COUNT), f"{COUNT} ns", "1.5ns", "now", [1.0], {"at": 1.0}]
)
def test_what_is_neither_is_refused_by_name(value: Any) -> None:
    with pytest.raises(StateDecodeError, match="created_at is not a number"):
        as_instant(value, "created_at")


def test_a_ratio_is_read_as_no_count() -> None:
    """``as_float`` reads what is no instant: a count there is a damaged payload."""

    assert as_float(1.5, "speed") == 1.5
    with pytest.raises(StateDecodeError, match="speed is not a number"):
        as_float(f"{COUNT}ns", "speed")


# --------------------------------------------------------------------------- #
# The version that may state one
# --------------------------------------------------------------------------- #


def _check(declared: int | None, written: int, counted: bool, merged: bool = False) -> None:
    require_written_version(
        "ledger", declared, written, current=5, earliest=3, counted=counted, merged=merged
    )


def test_a_count_is_stated_by_the_newest_version_alone() -> None:
    _check(5, 5, counted=True)
    for declared in (1, 2, 3, 4):
        with pytest.raises(StateDecodeError, match=f"version {declared} and holds .* version 5 s"):
            _check(declared, 5, counted=True)
    with pytest.raises(StateDecodeError, match="no schema version and holds an instant counted"):
        _check(None, 5, counted=True)
    for merged in (False, True):  # A chain is no exception: its newest link declares it.
        with pytest.raises(StateDecodeError, match="which only version 5 states"):
            _check(4, 5, counted=True, merged=merged)


def test_a_payload_declares_the_version_it_is_written_at() -> None:
    for version in (3, 4, 5):
        _check(version, version, counted=False)
    for declared, written in ((4, 3), (5, 3), (5, 4), (3, 4), (4, 5)):
        with pytest.raises(
            StateDecodeError,
            match=f"version {declared}, and what it holds is written at version {written}",
        ):
            _check(declared, written, counted=False)


def test_an_older_payload_was_upgraded_on_its_way_and_declares_what_it_was() -> None:
    for declared in (None, 1, 2):
        for written in (3, 4, 5):
            _check(declared, written, counted=False)


def test_a_chain_may_declare_more_than_what_is_left_of_it_needs() -> None:
    """The entry that needed the newer version was dropped by the run's retention since."""

    _check(5, 3, counted=False, merged=True)
    _check(4, 3, counted=False, merged=True)
    with pytest.raises(StateDecodeError, match="is written at version 4"):
        _check(3, 4, counted=False, merged=True)


def test_a_payload_being_migrated_is_held_to_nothing_here() -> None:
    with restating(Instant.nearest):
        _check(3, 5, counted=True)
    with pytest.raises(StateDecodeError):
        _check(3, 5, counted=True)


# --------------------------------------------------------------------------- #
# The step to it
# --------------------------------------------------------------------------- #


def test_the_step_to_a_count_changes_nothing_that_was_written() -> None:
    history = SchemaHistory("ledger", 2, (whole_nanoseconds_step(1),))
    payload = {"schema_version": 1, "at": 1.5}
    upgraded, declared = history.read(payload)
    assert (upgraded, declared) == ({"schema_version": 2, "at": 1.5}, 1)
    assert payload == {"schema_version": 1, "at": 1.5}
    step = whole_nanoseconds_step(1)
    assert not step.in_place
    assert "stays" in step.change and "version 2 may state an instant" in step.change


@pytest.mark.parametrize(
    "error", [KeyError("at"), TypeError("no"), AttributeError("no"), ValueError("no"), IndexError()]
)
def test_a_payload_its_own_version_could_not_have_written_is_refused(error: Exception) -> None:
    """What a step finds missing, or not what it was, is the payload's damage, by name."""

    def upgrade(payload: dict[str, Any]) -> dict[str, Any]:
        raise error

    history = SchemaHistory("ledger", 2, (SchemaStep(1, "moved a field", upgrade=upgrade),))
    with pytest.raises(StateDecodeError, match="ledger snapshot declares schema version 1") as info:
        history.upgrade({"schema_version": 1})
    assert type(error).__name__ in str(info.value)
    assert info.value.__cause__ is error


def test_an_instant_that_is_not_finite_is_read_and_left_to_its_field_to_refuse() -> None:
    assert math.isnan(as_instant(math.nan, "at"))
