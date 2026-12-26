"""How a figure is rounded: its places, and where a tie goes (v4.4, ADR-0090)."""

from __future__ import annotations

from decimal import ROUND_DOWN, ROUND_UP, Decimal, localcontext

import pytest

from alphalab.conventions import MAX_ROUNDING_PLACES, DecimalRounding, Ties
from alphalab.conventions.exceptions import ConventionInputError

D = Decimal


@pytest.mark.parametrize(
    ("ties", "up", "down", "odd"),
    [
        # 0.5, -0.5 and 1.5 of a step.
        (Ties.UP, "0.001", "0.000", "0.002"),
        (Ties.AWAY_FROM_ZERO, "0.001", "-0.001", "0.002"),
        (Ties.EVEN, "0.000", "0.000", "0.002"),
    ],
)
def test_a_tie_goes_where_the_rounding_says(ties: Ties, up: str, down: str, odd: str) -> None:
    rounding = DecimalRounding(3, ties)

    assert rounding.round(D("0.0005")) == D(up)
    assert rounding.round(D("-0.0005")) == D(down)
    assert rounding.round(D("0.0015")) == D(odd)


@pytest.mark.parametrize("ties", Ties)
def test_a_value_that_is_not_a_tie_goes_to_its_nearest_step(ties: Ties) -> None:
    rounding = DecimalRounding(3, ties)

    for value, nearest in (
        ("0.00050001", "0.001"),
        ("0.00049999", "0.000"),
        ("-0.00050001", "-0.001"),
        ("-0.00049999", "0.000"),
        ("0.0123", "0.012"),
        ("-0.0127", "-0.013"),
        ("7", "7.000"),
    ):
        assert rounding.round(D(value)) == D(nearest), value


def test_a_hundred_thousandth_of_a_percentage_point_is_the_seventh_place() -> None:
    # "Rounded, if necessary, to the nearest one hundred-thousandth of a
    # percentage point, with 0.000005 being rounded upwards to 0.00001".
    note = DecimalRounding(7, Ties.UP)

    assert note.round(D("0.05312345")) == D("0.0531235")  # 5.312345% is 5.31235%
    assert note.round(D("0.053123449")) == D("0.0531234")
    assert str(note.round(D("0.05"))) == "0.0500000"  # stated to its places


def test_a_small_negative_rate_rounds_to_nothing_and_not_to_a_negative_nothing() -> None:
    for ties in Ties:
        assert str(DecimalRounding(4, ties).round(D("-0.00001"))) == "0.0000"


def test_a_rounding_does_not_depend_on_the_context_it_is_asked_in() -> None:
    value = D("0.123456789012345678901234567")
    expected = DecimalRounding(20, Ties.EVEN).round(value)

    for rounding in (ROUND_DOWN, ROUND_UP):
        with localcontext() as ctx:
            ctx.prec, ctx.rounding = 3, rounding
            assert DecimalRounding(20, Ties.EVEN).round(value) == expected
    assert expected == D("0.12345678901234567890")


@pytest.mark.parametrize("places", [-1, MAX_ROUNDING_PLACES + 1, True, 2.0, "7", None])
def test_a_rounding_to_no_whole_number_of_places_is_refused(places: object) -> None:
    with pytest.raises(ConventionInputError, match="whole number of decimal places"):
        DecimalRounding(places, Ties.UP)  # type: ignore[arg-type]


@pytest.mark.parametrize("ties", ["up", None, 1])
def test_where_a_tie_goes_is_stated(ties: object) -> None:
    with pytest.raises(ConventionInputError, match="states where a tie goes"):
        DecimalRounding(7, ties)  # type: ignore[arg-type]


def test_a_figure_with_no_room_for_its_places_is_refused() -> None:
    rounding = DecimalRounding(20, Ties.EVEN)

    assert rounding.round(D("99999999999999.5")) == D("99999999999999.5")
    with pytest.raises(ConventionInputError, match="more than 34 digits"):
        rounding.round(D("100000000000000.5"))


@pytest.mark.parametrize("value", [D("NaN"), D("Infinity"), 0.05, "0.05"])
def test_only_a_finite_decimal_is_rounded(value: object) -> None:
    with pytest.raises(ConventionInputError, match="finite Decimal"):
        DecimalRounding(7, Ties.UP).round(value)  # type: ignore[arg-type]
