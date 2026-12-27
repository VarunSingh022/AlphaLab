"""The day a period pays, and the dates a term index's forward is read over (v4.4, ADR-0090).

By hand, on two weekday calendars: London shut on Easter Monday, 6 April 2026,
and New York on Independence Day's Friday, 3 July 2026, both shut on Good
Friday, 3 April.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from alphalab.conventions import (
    BusinessDayConvention,
    DayCount,
    DecimalRounding,
    Tenor,
    Ties,
)
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.instrument.snapshot import capture, from_primitives
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.persistence.serializer import serialize
from alphalab.rates import (
    AveragedInArrears,
    CompoundedInArrears,
    CreditDefaultSwapTerms,
    DiscountCurve,
    FixedLeg,
    FloaterTerms,
    FloatingLeg,
    Indexation,
    IndexConventions,
    Interpolation,
    LegSchedule,
    LinkerTerms,
    Pillar,
    RatesInputError,
    SwapTerms,
    floater_maturity,
    leg_periods,
    rates_terms_from_primitives,
    rates_terms_to_primitives,
    swap_accrued,
    value_floater,
    value_swap,
)
from alphalab.rates.terms import states_v44_terms

D = Decimal
MODIFIED = BusinessDayConvention.MODIFIED_FOLLOWING
FOLLOWING = BusinessDayConvention.FOLLOWING
PRECEDING = BusinessDayConvention.PRECEDING
UNADJUSTED = BusinessDayConvention.UNADJUSTED
ACT360 = DayCount.ACT_360


@dataclass(frozen=True)
class Weekdays:
    holidays: frozenset[date] = field(default_factory=frozenset)

    def is_trading_day(self, day: date) -> bool:
        return day.weekday() < 5 and day not in self.holidays


GOOD_FRIDAY, EASTER_MONDAY, JULY_3 = date(2026, 4, 3), date(2026, 4, 6), date(2026, 7, 3)
CALENDARS = {
    "NY": Weekdays(frozenset({GOOD_FRIDAY, JULY_3})),
    "LON": Weekdays(frozenset({GOOD_FRIDAY, EASTER_MONDAY})),
}


def schedule(
    step: str = "3M",
    convention: BusinessDayConvention = MODIFIED,
    calendars: tuple[str, ...] = ("NY",),
    **stated: Any,
) -> LegSchedule:
    return LegSchedule(Tenor.parse(step), convention, calendars, False, **stated)


def payments(terms: LegSchedule, start: date, length: str) -> list[tuple[date, date]]:
    leg = FixedLeg(D("1"), D("0.04"), ACT360, terms)
    return [(p.end, p.pays) for p in leg_periods(leg, start, Tenor.parse(length), CALENDARS)]


# --- the day a period pays ----------------------------------------------------------------


def test_a_lag_counts_in_the_payment_calendars_where_they_are_stated() -> None:
    # A period ends on Thursday 2 April. Two New York days on is Tuesday the
    # 7th; two London days on, over Easter Monday too, Wednesday the 8th.
    start = date(2026, 1, 2)

    assert payments(schedule(payment_lag=2), start, "3M") == [(date(2026, 4, 2), date(2026, 4, 7))]
    assert payments(schedule(payment_lag=2, payment_calendars=("LON",)), start, "3M") == [
        (date(2026, 4, 2), date(2026, 4, 8))
    ]
    assert payments(schedule(payment_lag=2, payment_calendars=("NY", "LON")), start, "3M") == [
        (date(2026, 4, 2), date(2026, 4, 8))
    ]


def test_an_end_that_is_no_payment_day_moves_by_the_payment_convention() -> None:
    # New York is open on Easter Monday, where a period from 6 January ends.
    start = date(2026, 1, 6)
    for convention, pays in ((FOLLOWING, date(2026, 4, 7)), (PRECEDING, date(2026, 4, 2))):
        terms = schedule(payment_calendars=("LON",), payment_convention=convention)
        assert payments(terms, start, "6M")[0] == (EASTER_MONDAY, pays)
        # The second ends on Monday 6 July, a business day of both: it pays then.
        assert payments(terms, start, "6M")[1] == (date(2026, 7, 6), date(2026, 7, 6))


def test_an_unadjusted_period_accrues_to_its_date_and_pays_on_the_next_business_day() -> None:
    # A bond's coupon dated Sunday 3 May 2026 accrues to it and pays on Monday.
    terms = schedule(convention=UNADJUSTED, payment_convention=FOLLOWING)

    assert payments(terms, date(2026, 2, 3), "3M") == [(date(2026, 5, 3), date(2026, 5, 4))]
    assert payments(schedule(convention=UNADJUSTED), date(2026, 2, 3), "3M") == [
        (date(2026, 5, 3), date(2026, 5, 3))
    ]


def test_the_last_period_pays_by_its_own_lag() -> None:
    # A payment-delay note: each coupon two business days late, and the last
    # with the principal at maturity.
    late = payments(schedule(payment_lag=2, last_payment_lag=0), date(2026, 1, 6), "6M")
    assert late == [
        (EASTER_MONDAY, date(2026, 4, 8)),
        (date(2026, 7, 6), date(2026, 7, 6)),
    ]
    only_last = payments(schedule(last_payment_lag=1), date(2026, 1, 6), "6M")
    assert only_last == [(EASTER_MONDAY, EASTER_MONDAY), (date(2026, 7, 6), date(2026, 7, 7))]


def test_the_last_period_may_pay_on_its_end_where_the_others_count_a_lag_elsewhere() -> None:
    # Two London days late, but on time at maturity: an end that London is shut
    # on moves by the convention, which the others' lag never reads.
    terms = schedule(
        payment_lag=2,
        last_payment_lag=0,
        payment_calendars=("LON",),
        payment_convention=FOLLOWING,
    )
    paid = payments(terms, date(2025, 10, 6), "6M")

    assert paid == [
        (date(2026, 1, 6), date(2026, 1, 8)),
        (EASTER_MONDAY, date(2026, 4, 7)),
    ]


def test_the_same_calendars_stated_twice_are_the_same_terms() -> None:
    twice = schedule(calendars=("NY", "LON"), payment_lag=2, payment_calendars=("LON", "NY"))

    assert twice.payment_calendars == ()
    assert twice == schedule(calendars=("NY", "LON"), payment_lag=2)


@pytest.mark.parametrize(
    ("stated", "match"),
    [
        ({"payment_calendars": ("LON",)}, "its payment_convention, and none is assumed"),
        (
            {"payment_calendars": ("LON",), "payment_lag": 2, "last_payment_lag": 0},
            "its payment_convention, and none is assumed",
        ),
        ({"payment_convention": FOLLOWING}, "would move no payment"),
        (
            {"calendars": ("NY", "LON"), "payment_calendars": ("LON",)},
            "the payment's calendars move nothing",
        ),
        (
            {
                "calendars": ("NY", "LON"),
                "payment_calendars": ("LON",),
                "payment_convention": FOLLOWING,
            },
            "would move no payment",
        ),
        (
            {
                "payment_calendars": ("LON",),
                "payment_convention": FOLLOWING,
                "payment_lag": 2,
            },
            "state one or the other",
        ),
        (
            {"payment_calendars": ("LON",), "payment_convention": UNADJUSTED},
            "UNADJUSTED moves none",
        ),
        ({"payment_calendars": ("LON",), "payment_convention": "FOLLOWING"}, "or None"),
        ({"payment_calendars": "LON"}, "calendar"),
        ({"last_payment_lag": 0}, "a lag of its own states nothing"),
        ({"payment_lag": 2, "last_payment_lag": 2}, "a lag of its own states nothing"),
        ({"last_payment_lag": -1}, "last payment lag"),
    ],
)
def test_payment_terms_that_leave_a_day_unsaid_or_move_nothing_are_refused(
    stated: dict[str, Any], match: str
) -> None:
    with pytest.raises(RatesInputError, match=match):
        schedule(**stated)


def test_a_subset_of_the_accrual_calendars_may_count_a_lag() -> None:
    # Two business days of London alone, from an end both are open on.
    terms = schedule(calendars=("NY", "LON"), payment_lag=2, payment_calendars=("NY",))

    assert payments(terms, date(2026, 1, 2), "3M") == [(date(2026, 4, 2), date(2026, 4, 7))]
    on_time = schedule(
        calendars=("NY", "LON"), payment_lag=2, last_payment_lag=0, payment_calendars=("NY",)
    )
    assert payments(on_time, date(2026, 1, 2), "3M") == [(date(2026, 4, 2), date(2026, 4, 2))]


def test_a_contract_that_pays_on_its_periods_ends_refuses_a_payment_day_of_its_own() -> None:
    for stated in (
        {"payment_lag": 1},
        {"last_payment_lag": 1},
        {"payment_calendars": ("LON",), "payment_convention": FOLLOWING},
    ):
        premium = FixedLeg(D("1"), D("0.01"), ACT360, schedule(**stated))
        with pytest.raises(RatesInputError, match="pays on each period's end"):
            CreditDefaultSwapTerms("USD", date(2026, 1, 6), Tenor.parse("6M"), "ACME", premium)


# --- a coupon paid before its period ends -------------------------------------------------


def _curve(anchor: date, name: str = "FLAT", rate: float = 0.04) -> DiscountCurve:
    days = [date(anchor.year + k, anchor.month, 15) for k in range(1, 5)]
    return DiscountCurve(
        name,
        "USD",
        anchor,
        DayCount.ACT_365_FIXED,
        tuple(Pillar(d, math.exp(-rate * (d - anchor).days / 365.0)) for d in days),
        Interpolation.LOG_LINEAR_DISCOUNT,
        None,
    )


def test_a_coupon_paid_before_its_period_ends_has_accrued_nothing_since() -> None:
    # A Preceding payment on Thursday 2 April covers the days to Easter Monday.
    early = schedule(payment_calendars=("LON",), payment_convention=PRECEDING)
    swap = SwapTerms(
        "USD",
        date(2026, 1, 6),
        Tenor.parse("6M"),
        FixedLeg(D("1"), D("0.04"), ACT360, early),
        FloatingLeg(D("1"), "TERM", D("0"), ACT360, early, 0, "TEST"),
    )
    fixings = {
        ("TERM", date(2026, 1, 6)): D("0.03"),
        ("TERM", EASTER_MONDAY): D("0.031"),
    }

    before = swap_accrued(swap, date(2026, 4, 1), CALENDARS, fixings)
    after = swap_accrued(swap, date(2026, 4, 2), CALENDARS, fixings)

    assert before == pytest.approx(0.01 * 85 / 360, rel=1e-13)
    assert after == 0.0
    curve = _curve(date(2026, 4, 2))
    valued = value_swap(
        swap, discount=curve, projection=curve, calendars=CALENDARS, fixings=fixings
    )
    second = leg_periods(swap.fixed, swap.start, swap.length, CALENDARS)[1]
    assert dict(valued.legs)["fixed"] == pytest.approx(
        0.04 * second.accrual * curve.discount(second.pays), rel=1e-14
    )
    assert valued.accrued == 0.0


# --- a term index's own dates -------------------------------------------------------------

THREE_MONTHS = IndexConventions(Tenor.parse("3M"), 2, ACT360, MODIFIED, ("LON",), False)


def term_leg(
    conventions: IndexConventions | None = THREE_MONTHS, *, lag: int = 2, **stated: Any
) -> FloatingLeg:
    return FloatingLeg(
        D("1"), "TERM", D("0"), ACT360, schedule(**stated), lag, "TEST", None, conventions
    )


def test_a_term_index_fixes_and_deposits_on_its_own_calendar() -> None:
    # The second period starts on Easter Monday. In New York its rate would fix
    # on Wednesday 1 April; in London, shut that day and Good Friday, two days
    # before it is Wednesday the 1st as well, and the deposit starts on Tuesday
    # the 7th, a day after the period.
    first, second = leg_periods(term_leg(), date(2026, 1, 6), Tenor.parse("6M"), CALENDARS)

    assert (first.fixing, first.deposit) == (
        date(2026, 1, 2),
        (date(2026, 1, 6), date(2026, 4, 7)),
    )
    assert (second.start, second.end) == (EASTER_MONDAY, date(2026, 7, 6))
    assert (second.fixing, second.deposit) == (
        date(2026, 4, 1),
        (date(2026, 4, 7), date(2026, 7, 7)),
    )


def test_a_projected_forward_is_read_over_the_index_deposit_and_paid_over_the_period() -> None:
    curve = _curve(date(2025, 12, 1))
    note = FloaterTerms("USD", date(2026, 1, 6), Tenor.parse("6M"), term_leg(), D("1"))

    valued = value_floater(note, discount=curve, projection=curve, calendars=CALENDARS, fixings={})

    coupons = 0.0
    for start, end, begins, ends in (
        (date(2026, 1, 6), EASTER_MONDAY, date(2026, 1, 6), date(2026, 4, 7)),
        (EASTER_MONDAY, date(2026, 7, 6), date(2026, 4, 7), date(2026, 7, 7)),
    ):
        ratio = curve.discount(begins) / curve.discount(ends)
        forward = (ratio - 1.0) * 360 / (ends - begins).days
        coupons += forward * (end - start).days / 360 * curve.discount(end)
    assert dict(valued.legs)["coupons"] == pytest.approx(coupons, rel=1e-14)
    # Over the period instead, as a leg that states no conventions reads it.
    plain = replace(note, leg=term_leg(None))
    over = value_floater(plain, discount=curve, projection=curve, calendars=CALENDARS, fixings={})
    assert over.value == pytest.approx(curve.discount(date(2026, 1, 6)), rel=1e-14)
    assert over.value != valued.value
    assert "deposit=coupon|2026-04-06|2026-04-07|2026-07-07" in valued.canonical_key
    assert "deposit=" not in over.canonical_key


def test_an_index_rate_already_fixed_is_read_on_the_index_day() -> None:
    curve = _curve(date(2026, 4, 2))
    note = FloaterTerms("USD", date(2026, 1, 6), Tenor.parse("6M"), term_leg(), D("1"))
    fixed = {
        ("TERM", date(2026, 1, 2)): D("0.05"),
        ("TERM", date(2026, 4, 1)): D("0.06"),
    }

    valued = value_floater(
        note, discount=curve, projection=curve, calendars=CALENDARS, fixings=fixed
    )

    expected = 0.05 * 90 / 360 * curve.discount(EASTER_MONDAY)
    expected += 0.06 * 91 / 360 * curve.discount(date(2026, 7, 6))
    assert dict(valued.legs)["coupons"] == pytest.approx(expected, rel=1e-14)


def test_a_rate_that_resets_on_a_day_the_index_is_not_published_is_refused() -> None:
    # With no lag the second period would fix on Easter Monday, in London.
    with pytest.raises(RatesInputError, match="not published that day"):
        leg_periods(term_leg(lag=0), date(2026, 1, 6), Tenor.parse("6M"), CALENDARS)


def test_an_index_whose_deposit_ends_where_it_starts_has_no_rate() -> None:
    # A one-day deposit from a Thursday, moved back over Good Friday, ends on
    # the Thursday.
    overnight = IndexConventions(Tenor.parse("1D"), 0, ACT360, PRECEDING, ("LON",), False)
    with pytest.raises(RatesInputError, match="it has no rate"):
        leg_periods(term_leg(overnight, lag=0), date(2026, 4, 2), Tenor.parse("3M"), CALENDARS)


@pytest.mark.parametrize(
    ("changed", "match"),
    [
        ({"tenor": "3M"}, "tenor is a Tenor"),
        ({"spot_lag": -1}, "spot lag"),
        ({"day_count": DayCount.ACT_ACT_ICMA}, "day count"),
        ({"convention": "MODIFIED"}, "BusinessDayConvention"),
        ({"calendars": ()}, "calendar"),
        ({"end_of_month": 1}, "True or False"),
    ],
)
def test_malformed_index_conventions_are_refused(changed: dict[str, Any], match: str) -> None:
    with pytest.raises(RatesInputError, match=match):
        replace(THREE_MONTHS, **changed)


def test_an_overnight_leg_states_no_term_index() -> None:
    with pytest.raises(RatesInputError, match="no deposit dates of its own"):
        replace(term_leg(), reset_lag=0, compounding=CompoundedInArrears())
    with pytest.raises(RatesInputError, match="IndexConventions or None"):
        term_leg("3M")  # type: ignore[arg-type]
    with pytest.raises(RatesInputError, match="AveragedInArrears or None"):
        replace(term_leg(None), compounding="averaged")  # type: ignore[arg-type]


def test_a_floater_is_redeemed_on_the_day_its_last_coupon_pays() -> None:
    late = term_leg(payment_lag=2, last_payment_lag=0)
    note = FloaterTerms("USD", date(2026, 1, 6), Tenor.parse("6M"), late, D("1"))

    assert floater_maturity(note, CALENDARS) == date(2026, 7, 6)


# --- written and read back ----------------------------------------------------------------

NOTE_ROUNDING = DecimalRounding(7, Ties.UP)
PAID_ELSEWHERE = schedule(
    payment_lag=2, last_payment_lag=0, payment_calendars=("LON",), payment_convention=FOLLOWING
)


def _swap(floating: FloatingLeg, paid: LegSchedule | None = None) -> SwapTerms:
    fixed = FixedLeg(D("1"), D("0.035"), ACT360, schedule() if paid is None else paid)
    return SwapTerms("USD", date(2026, 1, 6), Tenor.parse("6M"), fixed, floating)


def _overnight(terms: CompoundedInArrears | AveragedInArrears) -> FloatingLeg:
    return FloatingLeg(D("1"), "SOFR", D("0"), ACT360, schedule(), 0, "FRBNY", terms)


STATED = {
    "payment": _swap(term_leg(None), PAID_ELSEWHERE),
    "index": _swap(term_leg()),
    "index calendars": _swap(_overnight(CompoundedInArrears(calendars=("NY",)))),
    "rounded": _swap(
        _overnight(
            CompoundedInArrears(
                2, True, rounding=NOTE_ROUNDING, daily_rounding=DecimalRounding(8, Ties.EVEN)
            )
        )
    ),
    "cut off": _swap(_overnight(CompoundedInArrears(last_lockout=1))),
    "averaged": _swap(_overnight(AveragedInArrears(5, calendars=("NY",)))),
    "averaged plainly": _swap(_overnight(AveragedInArrears())),
}


@pytest.mark.parametrize("terms", STATED.values(), ids=STATED)
def test_every_convention_is_written_and_read_back(terms: SwapTerms) -> None:
    written = json.loads(serialize(rates_terms_to_primitives(terms)))

    assert rates_terms_from_primitives(written) == terms
    assert states_v44_terms(terms)


def test_only_what_is_stated_is_written() -> None:
    plain = rates_terms_to_primitives(_swap(term_leg(None)))
    assert set(plain["floating"]) == {
        "notional",
        "index",
        "spread",
        "day_count",
        "schedule",
        "reset_lag",
        "fixing_source",
    }
    assert set(plain["floating"]["schedule"]) == {
        "step",
        "convention",
        "calendars",
        "end_of_month",
    }
    assert not states_v44_terms(_swap(term_leg(None)))
    compounded = rates_terms_to_primitives(_swap(_overnight(CompoundedInArrears())))
    assert set(compounded["floating"]["compounding"]) == {
        "lookback",
        "observation_shift",
        "lockout",
    }
    averaged = rates_terms_to_primitives(STATED["averaged plainly"])
    assert averaged["floating"]["compounding"]["method"] == "averaged"


def test_a_method_nobody_wrote_is_refused() -> None:
    written = rates_terms_to_primitives(STATED["averaged plainly"])
    written["floating"]["compounding"]["method"] = "flat"

    with pytest.raises(RatesInputError, match="compounded or averaged, not 'flat'"):
        rates_terms_from_primitives(written)


def _registry(terms: SwapTerms) -> InstrumentRegistry:
    economics = InstrumentEconomics(
        D("1"), SettlementModel.CASH_EQUITY, allows_negative_prices=True
    )
    record = InstrumentRecord(
        "USD-SWAP", AssetType.SWAP, "XOTC", "USD", economics=economics, terms=terms
    )
    return register_instruments(InstrumentRegistry(), (record,))


@pytest.mark.parametrize("terms", STATED.values(), ids=STATED)
def test_a_registry_of_them_is_written_at_version_5_and_not_read_as_an_older_one(
    terms: SwapTerms,
) -> None:
    snapshot = capture(_registry(terms))
    payload = json.loads(serialize(snapshot))

    assert snapshot.schema_version == 5
    assert from_primitives(payload) == snapshot
    with pytest.raises(StateDecodeError, match="written at version 5"):
        from_primitives({**payload, "schema_version": 4})


def test_a_linker_may_pay_on_the_next_business_day_of_an_unadjusted_date() -> None:
    # As Treasury inflation-protected securities do: accrued to the 15th, a
    # Sunday in November 2026, and paid on the 16th.
    leg = FixedLeg(
        D("100"),
        D("0.0125"),
        DayCount.ACT_ACT_ICMA,
        schedule("6M", UNADJUSTED, payment_convention=FOLLOWING),
    )
    terms = LinkerTerms(
        "USD",
        date(2026, 5, 15),
        Tenor.parse("6M"),
        leg,
        "US-CPI",
        3,
        Indexation.DAILY_INTERPOLATED,
        D("300"),
        True,
    )
    (period,) = leg_periods(terms.leg, terms.start, terms.length, CALENDARS)

    assert (period.end, period.pays) == (date(2026, 11, 15), date(2026, 11, 16))
    assert period.accrual == 0.5
    assert states_v44_terms(terms)
