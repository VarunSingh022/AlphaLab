"""A clonable state's copy is given its dictionary whole, one merge (TD-141).

TD-126 copied the execution path's states by their instance dictionary: a new
instance was asked for its dictionary, which was then filled from the
original's and updated with the changes. On CPython 3.13 and 3.14 asking a fresh
instance for its dictionary and filling it cost half again as much as building
the merged dictionary and giving it to the instance whole, and a record with a
fill copies two dozen states. The copy is what it was: the original's fields
with the changes over them, in the fields' order, in a dictionary of its own.
"""

from __future__ import annotations

import dataclasses
from decimal import Decimal

from alphalab.common.evolve import evolve
from alphalab.risk.state import RiskState
from tests.integration.harness import permissive_risk_limits


def _state() -> RiskState:
    return evolve(RiskState(active_limits=permissive_risk_limits()), cash=Decimal("100.00"))


def test_a_copy_holds_the_changes_over_the_original_in_field_order() -> None:
    original = _state()
    copied = evolve(original, cash=Decimal("250.00"), buying_power=Decimal("250.00"))
    assert copied == dataclasses.replace(
        original, cash=Decimal("250.00"), buying_power=Decimal("250.00")
    )
    assert (
        list(vars(copied)) == list(vars(original)) == [f.name for f in dataclasses.fields(copied)]
    )


def test_the_copy_owns_its_dictionary_and_the_original_is_untouched() -> None:
    original = _state()
    before = dict(vars(original))
    copied = evolve(original, cash=Decimal("250.00"))
    assert vars(copied) is not vars(original)
    assert vars(original) == before and original.cash == Decimal("100.00")
    # A later copy of the copy changes neither.
    again = evolve(copied, cash=Decimal("300.00"))
    assert (original.cash, copied.cash, again.cash) == (
        Decimal("100.00"),
        Decimal("250.00"),
        Decimal("300.00"),
    )
