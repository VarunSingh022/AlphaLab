"""What a forward is worth before it settles, at supplied forward rates (v4.4, ADR-0084).

By hand. 1,000,000 USD bought forward against INR at 83.50, its value date's
forward now 84.20:

* **Undiscounted**, the fixing at 84.20 would owe the buyer 1,000,000 x 0.70 =
  700,000 INR, which is 700,000 / 84.20 = 8,313.54 USD. A seller owes it.
* **Discounted** at 0.9967 it is 8,286.10: the unrounded 8,313.539192... times
  the factor, rounded once. Rounding before discounting would give 8,286.11.
* **Settled in rupees**, 700,000.00 INR, converted at the supplied spot rate.
* At a forward equal to the fixing, the mark is what the fixing books.

A deliverable 1,000,000 EUR bought at 1.0912 is worth 1,000,000 x (1.0950 -
1.0912) = 3,800 USD at a forward of 1.0950. Its two amounts are in the account's
cash at spot, 1.0900, worth 1,090,000 - 1,091,200 = -1,200 together, so valuing
it adds 5,000 to equity.

Between two quoted dates a rate is read linearly by calendar days, or refused, as
the policy states; outside them it is always refused. A curve is never read
inverted, before it was true, or older than the policy allows.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import pytest

from alphalab.persistence.exceptions import StateDecodeError
from alphalab.persistence.serializer import deserialize, serialize
from alphalab.portfolio.account import Account
from alphalab.portfolio.amounts import CurrencyAmounts
from alphalab.portfolio.engine import PortfolioEngine, PortfolioState
from alphalab.portfolio.exceptions import MixedCurrencyValuationError, PortfolioError
from alphalab.portfolio.forwards import (
    DiscountPoint,
    ForwardInterpolation,
    ForwardValuationPolicy,
    FxForwardCurve,
    FxForwardPoint,
    MissingForwardError,
    SettlementDiscounts,
    fixing_amount,
)
from alphalab.portfolio.fx import (
    NO_RATES,
    FutureDatedRateError,
    FxRate,
    FxRates,
    MissingRateError,
    StaleRateError,
)
from alphalab.portfolio.multi_strategy import MultiStrategyBook, StrategySleeve, value_book
from alphalab.portfolio.nav import NAVCalculator
from alphalab.portfolio.settlement import (
    FORWARD_BASE,
    FORWARD_QUOTE,
    FORWARD_QUOTE_CASH,
    NDF_NOTIONAL,
    pending_from,
)
from alphalab.portfolio.snapshot import capture, from_primitives, restore
from alphalab.portfolio.valuation import PortfolioValuation, forward_marks_in

D = Decimal
LINEAR, EXACT = ForwardInterpolation.LINEAR, ForwardInterpolation.EXACT
FACE = ForwardValuationPolicy(LINEAR, discounted=False, deliverable=True, max_age_seconds=None)
PRESENT = replace(FACE, discounted=True)

SPOT_DAY, FIXES, VALUE = date(2025, 7, 7), date(2025, 8, 5), date(2025, 8, 7)
TRADED, NOW, SETTLES = 10.0, 20.0, 100.0
INR = FxForwardCurve.of("USD", "INR", {SPOT_DAY: D("83.60"), VALUE: D("84.20")}, NOW, "a dealer")
EUR = FxForwardCurve.of("EUR", "USD", {SPOT_DAY: D("1.0905"), VALUE: D("1.0950")}, NOW, "a dealer")
USD_FACTORS = SettlementDiscounts.of("USD", {VALUE: D("0.9967")}, NOW, "a desk's curve")
SPOTS = (
    FxRate("INR", "USD", D("0.0119"), NOW, "spot"),
    FxRate("EUR", "USD", D("1.0900"), NOW, "spot"),
)
RATES = FxRates.of(SPOTS, forwards=[INR, EUR], discounts=[USD_FACTORS])


def account(policy: ForwardValuationPolicy | None = FACE) -> PortfolioState:
    book = PortfolioState(
        account=Account("ACC-FWD", "USD", "forwards", 1.0, metadata={}, forwards=policy)
    )
    book = PortfolioEngine.apply_deposit(book, D("2000000"), "USD", 1.0)
    return PortfolioEngine.apply_deposit(book, D("1000"), "INR", 1.0)


def ndf(
    state: PortfolioState,
    notional: str = "1000000",
    settles_in: str = "USD",
    commission: str = "0",
) -> PortfolioState:
    return PortfolioEngine.apply_ndf_deal(
        state,
        "USDINR-ASSET",
        D(notional),
        D("83.50"),
        D(commission),
        TRADED,
        "USD",
        "INR",
        settles_in,
        value_date=VALUE,
        settles_at=SETTLES,
        fixes_on=FIXES,
    )


def outright(
    state: PortfolioState, quantity: str = "1000000", *, forward: bool = True, commission: str = "0"
) -> PortfolioState:
    return PortfolioEngine.apply_fx_deal(
        state,
        "EURUSD-ASSET",
        D(quantity),
        D("1.0912"),
        D(commission),
        TRADED,
        "EUR",
        "USD",
        value_date=VALUE,
        settles_at=SETTLES,
        forward=forward,
        financed="EUR",
    )


def worth(state: PortfolioState, rates: FxRates = RATES, at: float = NOW) -> list[Decimal]:
    return [mark.value for mark in forward_marks_in(state, "USD", rates, at)[2]]


# --------------------------------------------------------------------------- #
# The policy is stated whole
# --------------------------------------------------------------------------- #


def test_a_policy_has_no_defaults_and_says_itself_in_a_sentence() -> None:
    with pytest.raises(TypeError):
        ForwardValuationPolicy()  # type: ignore[call-arg]

    assert FACE.statement == (
        "unsettled forwards valued at supplied forward rates, linearly between quoted value "
        "dates, undiscounted from their value dates"
    )
    assert ForwardValuationPolicy(EXACT, True, False, 3600.0).statement == (
        "unsettled non-deliverable forwards valued at supplied forward rates, at quoted value "
        "dates only, discounted from their value dates, at most 3600.0s old"
    )


@pytest.mark.parametrize(
    ("fields", "why"),
    [
        ({"interpolation": "linear"}, "as a ForwardInterpolation"),
        ({"discounted": 1}, "discounted is True or False"),
        ({"deliverable": None}, "deliverable is True or False"),
        ({"max_age_seconds": 0}, "positive number of seconds"),
        ({"max_age_seconds": -1.0}, "positive number of seconds"),
        ({"max_age_seconds": True}, "positive number of seconds"),
        ({"max_age_seconds": float("nan")}, "positive number of seconds"),
        ({"max_age_seconds": float("inf")}, "positive number of seconds"),
        ({"max_age_seconds": "60"}, "positive number of seconds"),
    ],
)
def test_a_policy_field_that_says_nothing_usable_is_refused(
    fields: dict[str, Any], why: str
) -> None:
    with pytest.raises(PortfolioError, match=why):
        replace(FACE, **fields)


# --------------------------------------------------------------------------- #
# A curve, and what it says of a date
# --------------------------------------------------------------------------- #


def test_a_quoted_date_reads_its_own_rate_and_a_date_between_is_linear_by_days() -> None:
    curve = FxForwardCurve.of(
        "USD", "INR", {VALUE: D("83.81"), SPOT_DAY: D("83.60")}, NOW, "a dealer"
    )
    # Built in any order, held in the dates' order.
    assert [point.value_date for point in curve.points] == [SPOT_DAY, VALUE]
    for policy in (LINEAR, EXACT):
        assert curve.rate_on(VALUE, policy).rate == D("83.81")
        assert not curve.rate_on(VALUE, policy).interpolated

    # 10 of the 31 days from 7 July to 7 August: 83.60 + 0.21 x 10 / 31.
    between = curve.rate_on(date(2025, 7, 17), LINEAR)
    assert between.interpolated and between.rate.quantize(D("0.0000001")) == D("83.6677419")
    assert (between.base, between.quote, between.value_date) == ("USD", "INR", date(2025, 7, 17))
    assert (between.as_of, between.source, between.derived) == (NOW, "a dealer", False)
    # Halfway in days is halfway in rate, exactly, whatever the dates.
    flat = FxForwardCurve.of(
        "USD", "INR", {date(2025, 1, 1): D(100), date(2025, 1, 3): D(300)}, 1, "s"
    )
    assert flat.rate_on(date(2025, 1, 2), LINEAR).rate == D(200)


def test_a_date_the_policy_interpolates_nothing_for_is_refused_naming_its_neighbours() -> None:
    with pytest.raises(MissingForwardError, match="between 2025-07-07 and 2025-08-07") as refused:
        INR.rate_on(date(2025, 7, 17), EXACT)
    assert "ForwardInterpolation.EXACT" in str(refused.value)


@pytest.mark.parametrize("interpolation", [LINEAR, EXACT])
@pytest.mark.parametrize("outside", [date(2025, 7, 6), date(2025, 8, 8)])
def test_a_date_outside_the_curve_is_refused_whatever_the_policy(
    outside: date, interpolation: ForwardInterpolation
) -> None:
    with pytest.raises(MissingForwardError, match=f"does not reach {outside.isoformat()}"):
        INR.rate_on(outside, interpolation)
    one_day = SettlementDiscounts.of("USD", {VALUE: D("0.99")}, NOW, "a desk's curve")
    with pytest.raises(MissingForwardError, match=f"does not reach {outside.isoformat()}"):
        one_day.factor_on(outside, interpolation)


def test_factors_read_as_a_curve_does() -> None:
    factors = SettlementDiscounts.of("USD", {VALUE: D("0.98"), SPOT_DAY: D("1")}, NOW, "a desk")
    assert factors.factor_on(VALUE, EXACT) == D("0.98")
    # 31 days between: one day in, 1 - 0.02 / 31.
    assert factors.factor_on(date(2025, 7, 8), LINEAR).quantize(D("0.00000001")) == D("0.99935484")
    with pytest.raises(MissingForwardError, match="between 2025-07-07 and 2025-08-07"):
        factors.factor_on(date(2025, 7, 8), EXACT)


def test_a_derived_curve_says_so_wherever_its_rate_goes() -> None:
    parity = FxForwardCurve.of("USD", "INR", {VALUE: D("84")}, NOW, "covered parity", derived=True)
    assert parity.derived and parity.rate_on(VALUE, EXACT).derived
    marks = forward_marks_in(ndf(account()), "USD", RATES.with_forwards(parity), NOW)[2]
    assert marks[0].forward.derived and marks[0].forward.source == "covered parity"


@pytest.mark.parametrize(
    ("build", "why"),
    [
        (lambda: FxForwardCurve("USD", "USD", INR.points, NOW, "s"), "for two currencies"),
        (lambda: FxForwardCurve(" ", "INR", INR.points, NOW, "s"), "for two currencies"),
        (lambda: FxForwardCurve("USD", "INR", (), NOW, "s"), "quotes no value date"),
        (
            lambda: FxForwardCurve("USD", "INR", tuple(reversed(INR.points)), NOW, "s"),
            "value dates are in order",
        ),
        (
            lambda: FxForwardCurve.of("USD", "INR", [(VALUE, D(84)), (VALUE, D(85))], NOW, "s"),
            "each is quoted once",
        ),
        (lambda: FxForwardCurve("USD", "INR", INR.points, float("nan"), "s"), "instant it was"),
        (lambda: FxForwardCurve("USD", "INR", INR.points, True, "s"), "instant it was"),
        (lambda: FxForwardCurve("USD", "INR", INR.points, NOW, "  "), "where it came from"),
        (lambda: FxForwardPoint(datetime(2025, 8, 7), D(84)), "is a calendar date"),
        (lambda: FxForwardPoint(VALUE, D(0)), "positive finite Decimal"),
        (lambda: FxForwardPoint(VALUE, D("Infinity")), "positive finite Decimal"),
        (lambda: FxForwardPoint(VALUE, 84.2), "positive finite Decimal"),  # type: ignore[arg-type]
        (lambda: DiscountPoint(VALUE, D("-0.99")), "positive finite Decimal"),
        (lambda: SettlementDiscounts(" ", USD_FACTORS.points, NOW, "s"), "names the currency"),
        (lambda: SettlementDiscounts("USD", (), NOW, "s"), "quotes no value date"),
        (lambda: SettlementDiscounts("USD", USD_FACTORS.points, NOW, ""), "where it came from"),
    ],
)
def test_a_curve_or_a_set_of_factors_that_could_not_be_attributed_is_refused(
    build: Any, why: str
) -> None:
    with pytest.raises(PortfolioError, match=why):
        build()


def test_a_factor_above_one_is_a_negative_rate_and_is_read() -> None:
    assert DiscountPoint(VALUE, D("1.0008")).factor == D("1.0008")


# --------------------------------------------------------------------------- #
# The table that holds them
# --------------------------------------------------------------------------- #


def test_a_table_holds_one_curve_a_pair_and_one_set_of_factors_a_currency() -> None:
    with pytest.raises(PortfolioError, match="Two forward curves quote USD/INR"):
        FxRates.of([], forwards=[INR, replace(INR, source="another")])
    with pytest.raises(PortfolioError, match="Two sets of discount factors are for USD"):
        FxRates.of([], discounts=[USD_FACTORS, replace(USD_FACTORS, source="another")])

    newer = replace(INR, as_of=NOW + 1)
    table = RATES.with_forwards(newer).with_rate(FxRate("GBP", "USD", D("1.27"), NOW, "spot"))
    assert table.forwards[("USD", "INR")] is newer and table.forwards[("EUR", "USD")] is EUR
    assert table.discounts == {"USD": USD_FACTORS}
    assert table.with_inverses().forwards == table.forwards
    # Curves convert nothing: a table holding only them is one with no rate.
    only_curves = NO_RATES.with_forwards(INR).with_discounts(USD_FACTORS)
    assert not only_curves and only_curves.pairs == ()
    with pytest.raises(MissingRateError):
        only_curves.convert(D(1), "INR", "USD", NOW)


def test_a_curve_is_never_read_inverted_future_dated_or_older_than_the_policy_allows() -> None:
    assert RATES.forward_at("USD", "INR", VALUE, NOW, FACE).rate == D("84.20")
    with pytest.raises(MissingForwardError, match="No forward curve for INR/USD") as missing:
        RATES.forward_at("INR", "USD", VALUE, NOW, FACE)
    assert "['EUR/USD', 'USD/INR']" in str(missing.value)
    with pytest.raises(FutureDatedRateError, match=r"was true at 20.0, after .* 19.0"):
        RATES.forward_at("USD", "INR", VALUE, NOW - 1, FACE)

    aged = replace(FACE, max_age_seconds=60.0)
    assert RATES.forward_at("USD", "INR", VALUE, NOW + 60, aged).rate == D("84.20")
    with pytest.raises(StaleRateError, match=r"is 61s old .* tolerates 60s"):
        RATES.forward_at("USD", "INR", VALUE, NOW + 61, aged)
    # The policy's limit is the curve's; the table's is its spot rates'.
    impatient = replace(RATES, max_age_seconds=1.0)
    assert impatient.forward_at("USD", "INR", VALUE, NOW + 60, FACE).rate == D("84.20")


def test_factors_are_held_to_the_same_rules() -> None:
    assert RATES.discount_at("USD", VALUE, NOW, PRESENT) == D("0.9967")
    with pytest.raises(MissingForwardError, match=r"No discount factors for EUR.*\['USD'\]"):
        RATES.discount_at("EUR", VALUE, NOW, PRESENT)
    with pytest.raises(FutureDatedRateError, match=r"set of USD discount factors was true at 20"):
        RATES.discount_at("USD", VALUE, NOW - 1, PRESENT)
    with pytest.raises(StaleRateError, match="set of USD discount factors is 61s old"):
        RATES.discount_at("USD", VALUE, NOW + 61, replace(PRESENT, max_age_seconds=60.0))


# --------------------------------------------------------------------------- #
# What an unsettled forward is worth
# --------------------------------------------------------------------------- #


def test_a_non_deliverable_forward_is_worth_what_its_fixing_would_owe() -> None:
    added, unrealized, (mark,), conversions = forward_marks_in(ndf(account()), "USD", RATES, NOW)
    assert mark.value == mark.added == added == unrealized == D("8313.54")
    assert (mark.forward.rate, mark.discount, mark.currency) == (D("84.20"), None, "USD")
    assert mark.asset_id == "USDINR-ASSET" and conversions == ()
    # A seller owes it, to the cent.
    assert worth(ndf(account(), "-1000000")) == [D("-8313.54")]


def test_a_discounted_value_is_rounded_once() -> None:
    (mark,) = forward_marks_in(ndf(account(PRESENT)), "USD", RATES, NOW)[2]
    assert mark.value == D("8286.10") and mark.discount == D("0.9967")
    # 8,313.54 x 0.9967 is 8,286.105..., which would round to the cent above.
    assert (D("8313.54") * D("0.9967")).quantize(D("0.01")) == D("8286.11")


def test_a_difference_paid_in_the_quote_currency_is_converted_at_spot() -> None:
    added, unrealized, (mark,), (conversion,) = forward_marks_in(
        ndf(account(), settles_in="INR"), "USD", RATES, NOW
    )
    assert (mark.value, mark.currency) == (D("700000.00"), "INR")
    assert added == unrealized == mark.added == D("8330.00")  # 700,000 x 0.0119
    assert conversion.amount == D("700000.00") and conversion.rate.source == "spot"
    with pytest.raises(MissingRateError, match="INR/USD"):
        forward_marks_in(ndf(account(), settles_in="INR"), "USD", NO_RATES.with_forwards(INR), NOW)


@pytest.mark.parametrize("settles_in", ["USD", "INR"])
@pytest.mark.parametrize("fixing", ["84.20", "83.50", "81.07", "90.123456"])
def test_the_last_mark_before_a_fixing_at_the_same_rate_is_what_the_fixing_books(
    fixing: str, settles_in: str
) -> None:
    state = ndf(account(), "1234567.89", settles_in)
    curve = FxForwardCurve.of("USD", "INR", {VALUE: D(fixing)}, NOW, "a dealer")
    (marked,) = forward_marks_in(state, "USD", RATES.with_forwards(curve), NOW)[2]
    deal = next(t for t in state.ledger.transactions if NDF_NOTIONAL in t.metadata)
    fixed = PortfolioEngine.fix_ndf(state, deal, D(fixing), "the fixing", NOW, NOW)
    booked = fixed.cash.balance(settles_in) - state.cash.balance(settles_in)
    assert marked.value == booked == fixed.realized_pnl.of(settles_in)


def test_a_fixing_is_paid_in_the_base_at_the_fixing_itself() -> None:
    assert fixing_amount(D(1000), D(80), D(100), in_base=False) == D(20000)
    assert fixing_amount(D(1000), D(80), D(100), in_base=True) == D(200)
    assert fixing_amount(D(-1000), D(80), D(100), in_base=True) == D(-200)


def test_a_deliverable_forward_replaces_its_two_amounts_at_spot() -> None:
    state = outright(account(), commission="25")
    added, unrealized, (mark,), conversions = forward_marks_in(state, "USD", RATES, NOW)
    # Worth 3,800 at the forward; its amounts at spot are worth -1,200.
    assert (mark.value, mark.currency, mark.forward.rate) == (D("3800.00"), "USD", D("1.0950"))
    assert added == mark.added == D("5000.00")
    # No position and no realization to come: it is not unrealized P&L.
    assert unrealized == 0
    assert [c.amount for c in conversions] == [D("1000000.00")]
    # The commission is not part of the deal's worth: it was paid at the trade.
    assert worth(outright(account())) == [D("3800.00")]
    # Sold, the same with the sign turned.
    assert worth(outright(account(), "-1000000")) == [D("-3800.00")]

    discounted = forward_marks_in(outright(account(PRESENT)), "USD", RATES, NOW)
    assert discounted[2][0].value == D("3787.46")  # 3,800 x 0.9967
    assert discounted[0] == D("3787.46") + D("1200.00")


def test_only_the_forwards_the_policy_covers_are_valued() -> None:
    ndfs_alone = replace(FACE, deliverable=False)
    state = ndf(outright(account(ndfs_alone)))
    assert [mark.asset_id for mark in forward_marks_in(state, "USD", RATES, NOW)[2]] == [
        "USDINR-ASSET"
    ]
    # A spot deal is not a forward, whatever the policy.
    assert worth(outright(account(), forward=False)) == []


def test_a_fixed_ndf_and_a_settled_forward_are_no_longer_valued() -> None:
    state = ndf(outright(account()))
    assert worth(state) == [D("3800.00"), D("8313.54")]  # in the order dealt
    deal = next(t for t in state.ledger.transactions if NDF_NOTIONAL in t.metadata)
    fixed = PortfolioEngine.fix_ndf(state, deal, D("84.00"), "the fixing", NOW, NOW)
    assert worth(fixed) == [D("3800.00")]
    # At the value date the outright's amounts are settled cash, and an unfixed NDF is still owed.
    assert worth(fixed, at=SETTLES) == []
    assert worth(state, at=SETTLES) == [D("8313.54")]
    assert worth(fixed, at=SETTLES - 1) == [D("3800.00")]


@pytest.mark.parametrize(
    ("policy", "rates", "why"),
    [
        (FACE, NO_RATES, "No forward curve for USD/INR"),
        (PRESENT, NO_RATES.with_forwards(INR), "No discount factors for USD"),
        (replace(FACE, interpolation=EXACT), RATES, None),
    ],
)
def test_a_valuation_missing_an_input_is_refused_and_one_with_all_of_them_is_not(
    policy: ForwardValuationPolicy, rates: FxRates, why: str | None
) -> None:
    state = ndf(account(policy))
    if why is None:
        assert worth(state, rates) == [D("8313.54")]
        return
    for value in (
        lambda: forward_marks_in(state, "USD", rates, NOW),
        lambda: NAVCalculator.of(
            replace(state, cash=account().cash.withdraw(D(1000), "INR")), "USD", rates, NOW
        ),
    ):
        with pytest.raises(MissingForwardError, match=why):
            value()


# --------------------------------------------------------------------------- #
# The account's equity
# --------------------------------------------------------------------------- #


def test_equity_and_net_asset_value_count_what_is_pending() -> None:
    state = ndf(outright(account(), commission="25"), commission="500")
    snapshot = PortfolioValuation.snapshot(state, NOW, "USD", RATES)
    # Cash at spot: 2,000,000 - 1,091,200 - 25 USD, 1,000,000 EUR and 500 INR.
    cash = D("908775.00") + D("1090000.00") + D("5.95")
    assert snapshot.cash == cash and snapshot.positions_value == 0
    assert snapshot.pending_value == D("5000.00") + D("8313.54")
    assert snapshot.equity == cash + D("13313.54") == NAVCalculator.of(state, "USD", RATES, NOW)
    assert snapshot.unrealized_pnl == D("8313.54") and snapshot.realized_pnl == 0
    assert [mark.value for mark in snapshot.forward_marks] == [D("3800.00"), D("8313.54")]
    assert snapshot.rate_sources == ("a dealer", "spot")
    # What cash and positions alone say, which is what every release before said.
    assert NAVCalculator.calculate(state.cash, state.positions, "USD", RATES, NOW) == cash


def test_an_account_that_states_nothing_is_worth_and_records_what_it_did() -> None:
    plain = ndf(outright(account(None)))
    added, unrealized, marks, conversions = forward_marks_in(plain, "USD", NO_RATES, NOW)
    assert added == unrealized == 0 and marks == () and conversions == ()
    snapshot = PortfolioValuation.snapshot(plain, NOW, "USD", RATES)
    assert snapshot.pending_value == 0 and snapshot.forward_marks == ()
    assert snapshot.equity == snapshot.cash == NAVCalculator.of(plain, "USD", RATES, NOW)
    for transaction in plain.ledger.transactions:
        assert not {FORWARD_BASE, FORWARD_QUOTE, FORWARD_QUOTE_CASH} & set(transaction.metadata)
    assert all(entry.forward is None for entry in plain.unsettled)
    payload = deserialize(serialize(capture(plain)))
    assert payload["schema_version"] == 5 and "forwards" not in payload["account"]


def test_no_conversion_is_done_for_a_deal_worth_nothing() -> None:
    at_rate = FxForwardCurve.of("USD", "INR", {VALUE: D("83.50")}, NOW, "a dealer")
    state = ndf(account(), settles_in="INR")
    added, _, (mark,), conversions = forward_marks_in(
        state, "USD", NO_RATES.with_forwards(at_rate), NOW
    )
    assert added == mark.value == 0 and conversions == ()


# --------------------------------------------------------------------------- #
# What is recorded, and read back
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "policy", [FACE, PRESENT, ForwardValuationPolicy(EXACT, False, False, 86400.0)]
)
def test_a_book_that_values_its_forwards_reads_back_equal_and_values_the_same(
    policy: ForwardValuationPolicy,
) -> None:
    state = ndf(ndf(outright(account(policy))), "-250000", "INR")
    payload = deserialize(serialize(capture(state)))
    assert payload["schema_version"] == 6
    assert payload["account"]["forwards"] == {
        "interpolation": policy.interpolation.value,
        "discounted": policy.discounted,
        "deliverable": policy.deliverable,
        "max_age_seconds": policy.max_age_seconds,
    }

    restored = restore(from_primitives(payload))
    assert restored == state and restored.account.forwards == policy
    assert restored.unsettled == state.unsettled == pending_from(state.ledger.transactions)
    table = RATES.with_discounts(replace(USD_FACTORS, currency="INR"))
    assert forward_marks_in(restored, "USD", table, NOW) == forward_marks_in(
        state, "USD", table, NOW
    )


@pytest.mark.parametrize(
    ("field", "value", "why"),
    [
        ("interpolation", "cubic", "account.forwards.interpolation"),
        ("discounted", 1, "account.forwards.discounted"),
        ("deliverable", None, "account.forwards.deliverable"),
        ("max_age_seconds", -5, "not a valuation of forwards"),
        ("max_age_seconds", "60", "account.forwards.max_age_seconds"),
    ],
)
def test_a_stored_policy_no_account_could_state_is_refused(
    field: str, value: object, why: str
) -> None:
    payload = deserialize(serialize(capture(account())))
    payload["account"]["forwards"][field] = value
    with pytest.raises(StateDecodeError, match=why):
        from_primitives(payload)
    del payload["account"]["forwards"][field]
    with pytest.raises(StateDecodeError, match=field):
        from_primitives(payload)


def test_a_payload_whose_version_and_account_disagree_is_refused() -> None:
    stated = deserialize(serialize(capture(account())))
    silent = deserialize(serialize(capture(account(None))))
    with pytest.raises(StateDecodeError, match="version 5, and its account is written at"):
        from_primitives({**stated, "schema_version": 5})
    with pytest.raises(StateDecodeError, match="version 6, and its account is written at"):
        from_primitives({**silent, "schema_version": 6})


def test_a_sleeve_is_worth_what_its_run_says_forwards_included() -> None:
    """The run's equity, in a book of strategies, whatever currencies its deals settle in."""

    state = ndf(ndf(outright(account(), commission="25"), commission="500"), "-250000", "INR")
    snapshot = PortfolioValuation.snapshot(state, NOW, "USD", RATES)
    sleeve = StrategySleeve.from_portfolio_state("S", state, rates=RATES, as_of=NOW)
    # The outright: 3,800.00 USD for what it is worth, less its own two amounts.
    # The NDFs: 8,313.54 USD, and -250,000 x 0.70 = -175,000.00 INR.
    assert sleeve.pending.of("EUR") == D("-1000000.00")
    assert sleeve.pending.of("USD") == D("3800.00") + D("1091200.00") + D("8313.54")
    assert sleeve.pending.of("INR") == D("-175000.00")

    plain = StrategySleeve.from_portfolio_state("T", account(None))
    book = MultiStrategyBook("P", (sleeve, plain), CurrencyAmounts())
    valued = value_book(book, reporting_currency="USD", rates=RATES, as_of=NOW)
    assert valued.strategy("S").nav == snapshot.equity
    assert valued.strategy("S").pending == valued.pending == snapshot.pending_value
    assert valued.strategy("T").pending == 0 and valued.lines == ()
    assert valued.nav == snapshot.equity + D("2000000") + D("11.90")
    assert valued.nav == valued.cash + valued.net_exposure + valued.pending


def test_a_sleeve_with_nothing_pending_has_the_identity_it_had() -> None:
    unvalued = StrategySleeve.from_portfolio_state("S", ndf(outright(account(None))))
    asked = StrategySleeve.from_portfolio_state(
        "S", ndf(outright(account(None))), rates=RATES, as_of=NOW
    )
    assert unvalued == asked and not unvalued.pending.currencies
    assert not [line for line in unvalued.rendering() if line.startswith("pending")]
    valued = StrategySleeve.from_portfolio_state("S", ndf(account()), rates=RATES, as_of=NOW)
    assert "pending=USD=8313.54" in valued.rendering()
    ids = {
        MultiStrategyBook("P", (sleeve,), CurrencyAmounts()).book_id
        for sleeve in (valued, replace(valued, pending=CurrencyAmounts()))
    }
    assert len(ids) == 2


def test_a_sleeve_is_not_made_of_a_run_whose_forwards_it_would_leave_out() -> None:
    with pytest.raises(PortfolioError, match=r"its unsettled forwards in \['USDINR-ASSET'\]"):
        StrategySleeve.from_portfolio_state("S", ndf(account()), rates=RATES)
    with pytest.raises(MissingForwardError, match="No forward curve for USD/INR"):
        StrategySleeve.from_portfolio_state("S", ndf(account()), as_of=NOW)
    # An account that states nothing is read as it was, and so is one with none unsettled.
    for state in (ndf(account(None)), account()):
        assert StrategySleeve.from_portfolio_state("S", state).cash.of("USD") == D("2000000")


def test_a_mixed_book_is_still_refused_before_its_forwards_are_read() -> None:
    with pytest.raises(MixedCurrencyValuationError):
        PortfolioValuation.snapshot(ndf(account()), NOW, "USD", NO_RATES)
