"""A bond's first coupon is interest from its issue, and its month-ends are month-ends (v4.5).

V45-F17 and V45-F38, held to the United States Treasury's own worked examples: 31 CFR Part
356, Appendix B, sections I.A.3 and I.A.4 (what a short and a long first payment come to) and
II.A to II.C (the prices of a regular note, one with a short first period and one with a long).

The Treasury discounts the first fraction of a period by simple interest. This module, like
the market, compounds it. The two prices differ by the ratio of those two factors alone, so its
published price is reached from ours by that ratio, and holds every payment and its time.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

import pytest

from alphalab.conventions.daycount import DayCount
from alphalab.conventions.rates import Compounding
from alphalab.macro.bond import (
    Bond,
    accrued_interest,
    cash_flows,
    clean_price,
    dirty_price,
    macaulay_duration,
    yield_from_clean_price,
)
from alphalab.macro.exceptions import MacroInputError

D = Decimal
CENT = Decimal("0.01")


def treasury(
    coupon: float, issued: date, due: date, *, face: str = "100", **stated: object
) -> Bond:
    return Bond(
        D(face), coupon, Compounding.SEMI_ANNUAL, issued, due, DayCount.ACT_ACT_ICMA, "USD",
        **stated,  # type: ignore[arg-type]
    )  # fmt: skip


SHORT_AMOUNT = treasury(
    0.08375, date(1990, 7, 2), date(1992, 6, 30), face="1000", end_of_month=True
)
LONG_AMOUNT = treasury(
    0.07875, date(1990, 12, 3), date(1996, 2, 15), face="1000", first_coupon=date(1991, 8, 15)
)


def _cents(amount: Decimal) -> Decimal:
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


def test_a_short_first_payment_is_the_treasurys() -> None:
    """182 days of 184 of 41.875: 41.42 on a thousand and 828.40 on twenty."""

    first, second, *_ = cash_flows(SHORT_AMOUNT)
    assert first.payment_date == date(1990, 12, 31)
    assert second.payment_date == date(1991, 6, 30)
    assert _cents(first.amount) == D("41.42")
    assert _cents(first.amount * 20) == D("828.40")
    assert second.amount == D("41.875")


def test_a_long_first_payment_is_the_treasurys() -> None:
    """A whole 39.375 and 74 days of 184 of another: 55.21 on a thousand, 386.47 on seven."""

    first, second, *_ = cash_flows(LONG_AMOUNT)
    assert (first.payment_date, second.payment_date) == (date(1991, 8, 15), date(1992, 2, 15))
    assert _cents(first.amount) == D("55.21")
    assert _cents(first.amount * 7) == D("386.47")
    assert second.amount == D("39.375")


REGULAR = treasury(0.0875, date(1990, 5, 15), date(2020, 5, 15))
SHORT = treasury(0.085, date(1990, 4, 2), date(1992, 3, 31))
LONG = treasury(0.085, date(1990, 3, 1), date(1995, 5, 15), first_coupon=date(1990, 11, 15))


@pytest.mark.parametrize(
    ("bond", "yielded", "fraction", "published"),
    [
        (REGULAR, 0.0884, 1.0, "99.057893"),
        (SHORT, 0.0859, 181 / 183, "99.838183"),
        (LONG, 0.0853, 75 / 181, "99.805118"),
    ],
)
def test_a_price_at_issue_is_the_treasurys(
    bond: Bond, yielded: float, fraction: float, published: str
) -> None:
    periodic = yielded / 2
    simple = 1 + periodic * fraction
    compounded: float = (1 + periodic) ** fraction
    price = float(dirty_price(bond, yielded, bond.issue_date)) * compounded / simple
    assert price == pytest.approx(float(published), abs=6e-7)


# --------------------------------------------------------------------------- #
# Accrued interest across the first period
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("bond", [SHORT, LONG, SHORT_AMOUNT, LONG_AMOUNT])
def test_interest_accrues_from_nothing_at_issue_to_the_first_coupon(bond: Bond) -> None:
    first = cash_flows(bond)[0]
    day, last = bond.issue_date, D(0)
    assert accrued_interest(bond, day) == 0
    while day < first.payment_date - timedelta(days=1):
        day += timedelta(days=1)
        accrued = accrued_interest(bond, day)
        assert accrued > last
        last = accrued
    assert first.amount - last < bond.face * D("0.0003")  # a day's worth is left
    assert accrued_interest(bond, first.payment_date) == 0


def test_a_short_first_period_under_30_360_by_hand() -> None:
    """Issued 10 February, first coupon 15 March: 35 days of 180 of 2.50."""

    bond = Bond(
        D(100), 0.05, Compounding.SEMI_ANNUAL, date(2024, 2, 10), date(2030, 3, 15),
        DayCount.THIRTY_360_US, "USD",
    )  # fmt: skip
    assert cash_flows(bond)[0].amount == (D("2.5") * 35 / 180).quantize(D("1E-8"))
    assert accrued_interest(bond, date(2024, 2, 10)) == 0
    assert accrued_interest(bond, date(2024, 3, 1)) == (D("2.5") * 21 / 180).quantize(D("1E-8"))


@pytest.mark.parametrize("bond", [SHORT, LONG])
@pytest.mark.parametrize("days", [0, 40, 100])
def test_a_yield_is_recovered_from_a_price_in_the_first_period(bond: Bond, days: int) -> None:
    settled = bond.issue_date + timedelta(days=days)
    price = clean_price(bond, 0.081, settled)
    assert yield_from_clean_price(bond, price, settled) == pytest.approx(0.081, abs=1e-8)
    assert 0 < macaulay_duration(bond, 0.081, settled) < 6


def test_a_bond_at_its_coupons_yield_is_worth_its_face_at_issue_however_it_began() -> None:
    """Interest from the issue date makes the price at issue par, but for how it is discounted."""

    for bond in (SHORT, LONG):
        price = dirty_price(bond, bond.coupon_rate, bond.issue_date)
        assert price == pytest.approx(D(100), abs=D("0.05"))


# --------------------------------------------------------------------------- #
# Month-ends, and what is refused
# --------------------------------------------------------------------------- #


def test_a_month_end_bond_pays_on_month_ends() -> None:
    due = date(2028, 2, 29)
    bond = treasury(0.04, date(2026, 2, 28), due, end_of_month=True)
    paid = [flow.payment_date for flow in cash_flows(bond)]
    assert paid == [date(2026, 8, 31), date(2027, 2, 28), date(2027, 8, 31), due]
    plain = treasury(0.04, date(2026, 2, 28), due)
    assert [flow.payment_date.day for flow in cash_flows(plain)] == [29, 28, 29, 29]


def test_what_does_not_fit_the_bond_is_refused() -> None:
    issued, due = date(2024, 1, 10), date(2030, 6, 15)
    with pytest.raises(MacroInputError, match="none of the bond's regular dates"):
        treasury(0.04, issued, due, first_coupon=date(2024, 12, 16))
    with pytest.raises(MacroInputError, match="none of the bond's regular dates"):
        treasury(0.04, issued, due, first_coupon=date(2023, 12, 15))
    with pytest.raises(MacroInputError, match="does not mature on its month's last day"):
        treasury(0.04, issued, due, end_of_month=True)
