"""A curve bootstrapped from par swaps on their own terms (v4.4, ADR-0090).

The check throughout is the instrument itself: a swap booked on the terms it
was quoted on is worth nothing on the curve, by
:func:`~alphalab.rates.value_swap`, whichever conventions it states.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest

from alphalab.conventions import BusinessDayConvention, DayCount, Tenor
from alphalab.rates import (
    AveragedInArrears,
    BootstrapError,
    CompoundedInArrears,
    CurveBootstrap,
    DepositQuote,
    DiscountCurve,
    Extrapolation,
    FixedLeg,
    FloatingLeg,
    IndexConventions,
    Interpolation,
    LegSchedule,
    ParSwapQuote,
    Pillar,
    RateQuote,
    RatesInputError,
    SwapQuote,
    SwapTerms,
    bootstrap_curve,
    leg_periods,
    overnight_days,
    value_swap,
)

D = Decimal
ACT360, ACT365 = DayCount.ACT_360, DayCount.ACT_365_FIXED
MODIFIED = BusinessDayConvention.MODIFIED_FOLLOWING
ANCHOR, SPOT = date(2026, 1, 2), date(2026, 1, 6)


@dataclass(frozen=True)
class Weekdays:
    holidays: frozenset[date] = field(default_factory=frozenset)

    def is_trading_day(self, day: date) -> bool:
        return day.weekday() < 5 and day not in self.holidays


NEW_YORK = Weekdays(
    frozenset({date(2026, 1, 1), date(2026, 1, 19), date(2026, 4, 3), date(2026, 7, 3)})
)
LONDON = Weekdays(frozenset({date(2026, 4, 3), date(2026, 4, 6), date(2027, 1, 4)}))
CALENDARS = {"NY": NEW_YORK, "LON": LONDON}
#: Every rate published before the anchor, and none after it.
PUBLISHED = {
    ("SOFR", day): D("0.0431")
    for day in (date(2025, 12, 1) + timedelta(k) for k in range(32))
    if NEW_YORK.is_trading_day(day)
}
PAR = {"1Y": "0.0421", "2Y": "0.0402", "3Y": "0.0391", "5Y": "0.0385"}
#: The same four, rising with maturity.
RISING = dict(zip(PAR, reversed(PAR.values()), strict=True))


def schedule(step: str, **stated: Any) -> LegSchedule:
    return LegSchedule(Tenor.parse(step), MODIFIED, ("NY",), False, **stated)


def swap(
    length: str,
    rate: str,
    *,
    compounding: CompoundedInArrears | AveragedInArrears | None = None,
    index: IndexConventions | None = None,
    spread: str = "0",
    floats: str = "3M",
    start: date = SPOT,
    **stated: Any,
) -> SwapTerms:
    return SwapTerms(
        "USD",
        start,
        Tenor.parse(length),
        FixedLeg(D("1"), D(rate), ACT360, schedule("1Y", **stated)),
        FloatingLeg(
            D("1"),
            "SOFR",
            D(spread),
            ACT360,
            schedule(floats, **stated),
            0 if compounding is not None else 2,
            "TEST",
            compounding,
            index,
        ),
    )


def bootstrap(quotes: list[RateQuote], **stated: Any) -> CurveBootstrap:
    return bootstrap_curve(
        "USD",
        "USD",
        ANCHOR,
        ACT365,
        Interpolation.LOG_LINEAR_DISCOUNT,
        quotes,
        tolerance=1e-14,
        max_iterations=100,
        **stated,
    )


LONDON_INDEX = IndexConventions(Tenor.parse("3M"), 2, ACT360, MODIFIED, ("LON",), True)
CONVENTIONS: dict[str, dict[str, Any]] = {
    "term": {},
    "term, its index's own dates": {"index": LONDON_INDEX},
    "term, six-month index paid quarterly": {
        "index": replace(LONDON_INDEX, tenor=Tenor.parse("6M")),
        "spread": "-0.0015",
    },
    "overnight": {"compounding": CompoundedInArrears(), "floats": "1Y", "payment_lag": 2},
    "overnight, paid on London's days": {
        "compounding": CompoundedInArrears(),
        "payment_lag": 2,
        "payment_calendars": ("NY", "LON"),
    },
    "overnight, five-day look-back": {"compounding": CompoundedInArrears(5), "spread": "0.0012"},
    "overnight, shifted": {"compounding": CompoundedInArrears(2, True)},
    "overnight, cut off": {"compounding": CompoundedInArrears(last_lockout=1)},
    "averaged": {"compounding": AveragedInArrears(), "payment_lag": 2},
    "averaged, five-day look-back": {"compounding": AveragedInArrears(5)},
}

OIS = DiscountCurve(
    "OIS",
    "USD",
    ANCHOR,
    ACT365,
    tuple(Pillar(date(2026 + k, 1, 20), 0.963**k) for k in range(1, 7)),
    Interpolation.LOG_LINEAR_DISCOUNT,
)


def quotes_on(stated: dict[str, Any], rates: dict[str, str] = PAR) -> list[RateQuote]:
    return [
        ParSwapQuote(swap(length, rate, **stated), CALENDARS, PUBLISHED)
        for length, rate in rates.items()
    ]


@pytest.mark.parametrize("stated", CONVENTIONS.values(), ids=CONVENTIONS)
@pytest.mark.parametrize("discount", [None, OIS], ids=["one curve", "against an OIS curve"])
@pytest.mark.parametrize("rates", [PAR, RISING], ids=["falling", "rising"])
def test_a_swap_booked_on_the_terms_it_was_quoted_on_is_worth_nothing(
    stated: dict[str, Any], discount: DiscountCurve | None, rates: dict[str, str]
) -> None:
    built = bootstrap(quotes_on(stated, rates), discount=discount)

    assert built.largest_error < 1e-13
    for quote in quotes_on(stated, rates):
        assert isinstance(quote, ParSwapQuote)
        valued = value_swap(
            quote.terms,
            discount=built.curve if discount is None else discount,
            projection=built.curve,
            calendars=CALENDARS,
            fixings=PUBLISHED,
        )
        assert abs(valued.value) < 1e-13
        assert valued.par_rate == pytest.approx(quote.quoted, abs=1e-13)


def test_the_plain_quote_and_the_same_terms_solve_the_same_curve() -> None:
    plain = bootstrap(
        [
            SwapQuote(
                SPOT,
                Tenor.parse(length),
                float(rate),
                Tenor.parse("1Y"),
                ACT360,
                Tenor.parse("3M"),
                MODIFIED,
                (NEW_YORK,),
                False,
            )
            for length, rate in PAR.items()
        ]
    )
    stated = bootstrap(quotes_on({}))

    for one, other in zip(plain.curve.pillars, stated.curve.pillars, strict=True):
        assert one.day == other.day
        assert one.discount == pytest.approx(other.discount, abs=2e-15)
    assert plain.bootstrap_id != stated.bootstrap_id


def test_a_forward_read_over_the_period_is_not_the_index_rate() -> None:
    # What the plain quote's reading leaves on the table: the same swaps, their
    # index's deposits a day or two off their periods, valued on its curve.
    plain = bootstrap(quotes_on({}), extrapolation=Extrapolation.FLAT_FORWARD)
    residual = [
        value_swap(
            swap(length, rate, index=LONDON_INDEX),
            discount=plain.curve,
            projection=plain.curve,
            calendars=CALENDARS,
            fixings=PUBLISHED,
        ).value
        for length, rate in PAR.items()
    ]

    assert max(map(abs, residual)) > 1e-6


def test_a_quotes_pillar_is_the_last_date_it_reads() -> None:
    def pillar(**stated: Any) -> date:
        return ParSwapQuote(swap("1Y", "0.04", **stated), CALENDARS, PUBLISHED).pillar

    end = date(2027, 1, 6)
    assert pillar() == end
    assert pillar(compounding=CompoundedInArrears(), payment_lag=2) == date(2027, 1, 8)
    # The index's last deposit starts on 6 October and, for six months, ends in April.
    assert pillar(index=replace(LONDON_INDEX, tenor=Tenor.parse("6M"))) == date(2027, 4, 6)
    # With a look-back the last rate read matures before the last coupon pays.
    assert pillar(compounding=CompoundedInArrears(5)) == end


def test_the_rates_read_before_the_anchor_are_in_the_problem() -> None:
    # Spot is two business days on, so a five-day look-back reads three days
    # before the anchor and no more.
    built = bootstrap(quotes_on({"compounding": CompoundedInArrears(5)}))
    lines = [line for line in built.canonical_key.split("\n") if line.startswith("fixing=")]

    assert lines == [f"fixing=SOFR|2025-12-{day}|0.0431" for day in (29, 30, 31)]
    revised = {**PUBLISHED, ("SOFR", date(2025, 12, 30)): D("0.0450")}
    moved = bootstrap(
        [
            ParSwapQuote(swap(length, rate, compounding=CompoundedInArrears(5)), CALENDARS, revised)
            for length, rate in PAR.items()
        ]
    )
    assert moved.bootstrap_id != built.bootstrap_id
    assert moved.curve.curve_id != built.curve.curve_id
    with pytest.raises(RatesInputError, match="2025-12-29 is not supplied"):
        bootstrap(
            [ParSwapQuote(swap("1Y", "0.04", compounding=CompoundedInArrears(5)), CALENDARS, {})]
        )


def test_a_day_no_date_falls_on_moves_a_quotes_identity() -> None:
    # Closed on Wednesday 11 February, New York places every period as before.
    shut = {**CALENDARS, "NY": Weekdays(NEW_YORK.holidays | {date(2026, 2, 11)})}
    terms = swap("1Y", "0.04", compounding=CompoundedInArrears())
    one, other = (ParSwapQuote(terms, calendars, {}) for calendars in (CALENDARS, shut))

    def bounds(quote: ParSwapQuote) -> list[tuple[date, date, date]]:
        periods = (*quote.fixed_periods, *quote.floating_periods)
        return [(p.start, p.end, p.pays) for p in periods]

    assert bounds(one) == bounds(other)
    assert one.canonical() != other.canonical()


def test_a_quote_places_its_periods_as_its_legs_do() -> None:
    terms = swap("2Y", "0.04", compounding=CompoundedInArrears(2, True), payment_lag=2)
    quote = ParSwapQuote(terms, CALENDARS, {})

    assert quote.fixed_periods == leg_periods(terms.fixed, SPOT, Tenor.parse("2Y"), CALENDARS)
    first = quote.floating_periods[0]
    assert first.overnight == overnight_days(terms.floating, first.start, first.end, CALENDARS)
    assert quote.quoted == 0.04
    assert hash(quote) == hash(ParSwapQuote(terms, CALENDARS, PUBLISHED))
    assert quote != ParSwapQuote(terms, CALENDARS, PUBLISHED)


def test_a_quote_keeps_what_it_was_given() -> None:
    fixings = dict(PUBLISHED)
    quote = ParSwapQuote(swap("1Y", "0.04"), CALENDARS, fixings)
    fixings.clear()

    assert quote.fixings == PUBLISHED


def test_a_par_swap_bootstraps_beside_every_other_quote() -> None:
    deposit = DepositQuote(ANCHOR, date(2026, 4, 2), 0.043, ACT360)
    ois = {"compounding": CompoundedInArrears(), "payment_lag": 2}
    built = bootstrap([deposit, *quotes_on(ois)])

    assert built.repricing[0].pillar == date(2026, 4, 2)
    assert built.largest_error < 1e-13


def test_a_swap_that_starts_before_the_curve_is_refused_by_name() -> None:
    early = ParSwapQuote(swap("1Y", "0.04", start=date(2025, 12, 30)), CALENDARS, PUBLISHED)
    named = r"The par swap of 1Y from 2025-12-30 on SOFR at 0\.04 reads 2025-12-30"
    with pytest.raises(RatesInputError, match=named):
        bootstrap([early])


def test_two_quotes_of_one_pillar_are_named_shortly() -> None:
    pair: list[RateQuote] = [
        ParSwapQuote(swap("1Y", rate), CALENDARS, PUBLISHED) for rate in ("0.04", "0.041")
    ]
    with pytest.raises(RatesInputError) as refused:
        bootstrap(pair)

    assert "both reach 2027-01-06" in str(refused.value)
    assert "{" not in str(refused.value)


@pytest.mark.parametrize(
    ("terms", "calendars", "fixings", "match"),
    [
        ("1Y at 4%", CALENDARS, {}, "SwapTerms"),
        (swap("1Y", "0.04"), (NEW_YORK,), {}, "calendars are a mapping"),
        (swap("1Y", "0.04"), CALENDARS, None, "fixings are a mapping"),
        (swap("1Y", "0.04"), {"LON": LONDON}, {}, "no calendar of that id"),
    ],
)
def test_a_malformed_quote_is_refused(
    terms: object, calendars: object, fixings: object, match: str
) -> None:
    with pytest.raises(RatesInputError, match=match):
        ParSwapQuote(terms, calendars, fixings)  # type: ignore[arg-type]


def _two_years(last: str) -> list[RateQuote]:
    """A year at 4% and two at ``last``, each averaged and paid once a year."""

    stated = {"compounding": AveragedInArrears(), "floats": "1Y"}
    return quotes_on(stated, {"1Y": "0.04", "2Y": last})


def _bootstrap(quotes: list[RateQuote], how: Interpolation) -> CurveBootstrap:
    return bootstrap_curve(
        "USD", "USD", ANCHOR, ACT365, how, quotes, tolerance=1e-14, max_iterations=100
    )


@pytest.mark.parametrize("how", Interpolation)
@pytest.mark.parametrize("last", ["0.0400", "0.0410", "0.10", "0.25", "0.30"])
def test_of_two_forwards_that_reprice_an_average_the_lower_is_solved(
    last: str, how: Interpolation
) -> None:
    # An average rate over the second year, discounted from its end, is worth f * exp(-f): it
    # rises to a forward of 100% and falls after. Where par rates rise, the residual is
    # positive at both ends of the range, and a second forward of several hundred per cent
    # reprices the swap too.
    quotes = _two_years(last)
    built = _bootstrap(quotes, how)
    first, second = built.curve.pillars
    years = (second.day - first.day).days / 365
    solved = math.log(first.discount / second.discount) / years
    second_quote = quotes[1]
    assert isinstance(second_quote, ParSwapQuote)

    def worth(forward: float) -> float:
        pillar = Pillar(second.day, first.discount * math.exp(-forward * years))
        curve = DiscountCurve("TRY", "USD", ANCHOR, ACT365, (first, pillar), how)
        return value_swap(
            second_quote.terms,
            discount=curve,
            projection=curve,
            calendars=CALENDARS,
            fixings=PUBLISHED,
        ).value

    # Receiving fixed is worth something at every lower forward tried, and less past it.
    lower = [solved - step for step in (0.001, 0.01, 0.1, 0.5) if solved - step > -1.0]
    assert built.largest_error < 1e-13
    assert all(worth(forward) > 0.0 for forward in (-1.0, *lower))
    assert worth(solved + 0.001) < 0.0


@pytest.mark.parametrize("how", Interpolation)
def test_an_average_no_forward_reprices_is_refused(how: Interpolation) -> None:
    # A second year averaging f is worth at most 1/e of its notional, at 100%.
    named = r"No discount factor at 2028-01-06 reprices The par swap of 2Y .* at 0\.31"
    with pytest.raises(BootstrapError, match=named):
        _bootstrap(_two_years("0.31"), how)


def test_an_overnight_curve_is_its_annual_par_rates() -> None:
    # By hand: one annual period compounding to P(start) / P(end), paid on its
    # end, and a par rate c: c * tau = P(start) / P(end) - 1.
    quote = ParSwapQuote(
        swap("1Y", "0.0421", compounding=CompoundedInArrears(), floats="1Y"), CALENDARS, {}
    )
    curve = bootstrap([quote]).curve
    growth = curve.discount(SPOT) / curve.discount(date(2027, 1, 6))

    assert growth == pytest.approx(1 + 0.0421 * 365 / 360, abs=1e-13)
    assert math.isclose(quote.fixed_periods[0].accrual, 365 / 360)
