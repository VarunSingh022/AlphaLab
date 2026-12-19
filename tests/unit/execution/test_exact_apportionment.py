"""Exact apportionment of a schedule, chosen by the researcher (v4.4, ledger FUT-048).

FUT-048's completion criterion: apportionment over exact shares, equal shares
tying to the earliest slice, and the identity change stated. The default --
the 34-digit shares every run used before v4.4 -- allocates and identifies
exactly as before (EXE-015's pins); ``Apportionment.EXACT`` is a stated choice,
rendered into the configuration's identity and the algorithm book only when
chosen.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from alphalab.backtesting.algorithmic import _algorithm_in, _algorithm_out
from alphalab.core.enums import OrderType
from alphalab.execution import Apportionment
from alphalab.execution.algorithms import (
    TWAP,
    VWAP,
    AlgorithmTerms,
    IntervalVolume,
    MissingVolumePolicy,
    Urgency,
    VolumeProfile,
    _render_algorithm,
    algorithm_configuration_id,
    plan_schedule,
)

D = Decimal


def _terms(end: float = 300.0) -> AlgorithmTerms:
    return AlgorithmTerms(0.0, end, D("1"), OrderType.MARKET, None)


def _profile(*volumes: str) -> VolumeProfile:
    return VolumeProfile(
        tuple(
            IntervalVolume(index * 100.0, (index + 1) * 100.0, D(volume))
            for index, volume in enumerate(volumes)
        ),
        "twenty-day average",
    )


def _units(quantity: str, algorithm: TWAP | VWAP) -> list[int]:
    schedule = plan_schedule(D(quantity), algorithm, _terms())
    assert schedule.slices[-1].target == D(quantity), "the schedule completes the parent"
    return [int(planned.quantity) for planned in schedule.slices]


@pytest.mark.parametrize(
    ("quantity", "slices", "rounded", "exact"),
    [
        ("10", 3, [3, 4, 3], [4, 3, 3]),
        ("100", 3, [33, 34, 33], [34, 33, 33]),
        ("11", 3, [4, 4, 3], [4, 4, 3]),
        ("2", 3, [1, 1, 0], [1, 1, 0]),
        ("7", 6, [2, 1, 1, 1, 1, 1], [2, 1, 1, 1, 1, 1]),
        ("1", 4, [1, 0, 0, 0], [1, 0, 0, 0]),
    ],
)
def test_equal_shares_tie_to_the_earliest_slice_only_when_exact(
    quantity: str, slices: int, rounded: list[int], exact: list[int]
) -> None:
    assert _units(quantity, TWAP(slices, Urgency.neutral())) == rounded
    assert _units(quantity, TWAP(slices, Urgency.neutral(), Apportionment.ROUNDED)) == rounded
    assert _units(quantity, TWAP(slices, Urgency.neutral(), Apportionment.EXACT)) == exact


def test_a_vwap_over_equal_volumes_ties_exactly() -> None:
    rounded = VWAP(_profile("5", "5", "5"), MissingVolumePolicy.REFUSE, Urgency.neutral())
    exact = VWAP(
        _profile("5", "5", "5"),
        MissingVolumePolicy.REFUSE,
        Urgency.neutral(),
        Apportionment.EXACT,
    )

    assert _units("10", rounded) == [3, 4, 3]
    assert _units("10", exact) == [4, 3, 3]
    # Unequal volumes: the exact shares are 20/9, 30/9 and 40/9 of ten units.
    uneven = VWAP(
        _profile("2", "3", "4"), MissingVolumePolicy.REFUSE, Urgency.neutral(), Apportionment.EXACT
    )
    assert _units("10", uneven) == [2, 3, 5]


def test_a_curved_urgency_apportions_its_34_digit_trajectory_exactly() -> None:
    urgency = Urgency(D("1.5"))

    assert _units("10", TWAP(3, urgency, Apportionment.EXACT)) == _units("10", TWAP(3, urgency))
    assert sum(_units("1000", TWAP(12, urgency, Apportionment.EXACT))) == 1000


def test_the_default_keeps_every_identity_and_exact_is_its_own() -> None:
    neutral = Urgency.neutral()
    default, rounded, exact = (
        TWAP(3, neutral),
        TWAP(3, neutral, Apportionment.ROUNDED),
        TWAP(3, neutral, Apportionment.EXACT),
    )

    assert algorithm_configuration_id(default) == algorithm_configuration_id(rounded)
    assert "apportionment=exact" not in _render_algorithm(default)
    assert _render_algorithm(exact)[-1] == "apportionment=exact"
    assert algorithm_configuration_id(exact) != algorithm_configuration_id(default)
    # The schedule's own identity follows its slices: equal where they are.
    eleven = (plan_schedule(D("11"), algorithm, _terms()) for algorithm in (default, exact))
    assert len({schedule.schedule_id for schedule in eleven}) == 1


def test_the_algorithm_book_writes_the_choice_only_when_made() -> None:
    neutral = Urgency.neutral()
    vwap = VWAP(_profile("1", "2"), MissingVolumePolicy.REFUSE, neutral, Apportionment.EXACT)

    assert "apportionment" not in _algorithm_out(TWAP(3, neutral))
    for algorithm in (TWAP(3, neutral), TWAP(3, neutral, Apportionment.EXACT), vwap):
        assert _algorithm_in(_algorithm_out(algorithm)) == algorithm
    assert _algorithm_out(vwap)["apportionment"] == "exact"
