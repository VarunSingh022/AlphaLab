"""What a margin agreement requires of FX forwards, and what is posted (v4.4, ADR-0085).

By hand. 1,000,000 EUR bought forward at 1.1000 with a 25.00 USD commission, in a
dollar account, under an agreement for 5% initial and 3% maintenance of the
notional, beyond 10,000, at least 5,000 a transfer, in thousands:

=======  ===========  ==============  ==============  =======  ===========
EUR/USD  worth        initial         maintenance     posted   moves
=======  ===========  ==============  ==============  =======  ===========
1.1000        -25.00       45,025.00       23,025.00        0   +46,000
1.0900    -10,025.00       54,525.00       32,725.00        0   +55,000
1.0900    -10,025.00       54,525.00       32,725.00   46,000         0
1.0500    -50,025.00       92,525.00       71,525.00   55,000   +38,000
1.1200    +19,975.00       26,025.00        3,625.00   55,000   -28,000
1.2000    +99,975.00            0.00            0.00   55,000   -55,000
=======  ===========  ==============  ==============  =======  ===========

At 1.0900, 5% of 1,090,000 is 54,500; with the 10,025 lost and less the 10,000
threshold, 54,525 is required, and 55,000 is called. Between the two
requirements nothing moves. When the dealer posts too, beyond 10,000 of its own,
1.2000 leaves the account a claim of 99,975 - 60,000 = 39,975: the dealer owes
29,975 of collateral, so all 55,000 comes back and 29,000 more with it.

What offsets what is the agreement's: 1,000,000 bought for October and 600,000
sold for November are 400,000 when the pair nets, and 1,600,000 when each date
stands alone. An NDF counts until it is fixed, by what its account's policy
values it at.

Posting moves no balance and no equity, only what may be spent.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from alphalab.common.currency_units import CurrencyUnits
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.persistence.serializer import deserialize, serialize
from alphalab.portfolio.account import Account
from alphalab.portfolio.agreements import (
    FxCloseOut,
    FxMarginAgreement,
    FxMarginRate,
    FxNetting,
    posted_in,
)
from alphalab.portfolio.engine import PortfolioEngine, PortfolioState
from alphalab.portfolio.events import CollateralMoved, FxDealBooked
from alphalab.portfolio.exceptions import (
    InsufficientFundsError,
    InvalidTransactionError,
    PortfolioError,
)
from alphalab.portfolio.forwards import (
    ForwardInterpolation,
    ForwardValuationPolicy,
    FxForwardCurve,
)
from alphalab.portfolio.fx import FxRate, FxRates, MissingRateError
from alphalab.portfolio.fx_margin import (
    FxMarginExposure,
    FxMarginPosition,
    collateral_transfer,
    fx_margin_positions,
)
from alphalab.portfolio.nav import NAVCalculator
from alphalab.portfolio.settlement import FX_AGREEMENT, FX_PARTS, pending_from
from alphalab.portfolio.snapshot import capture, from_primitives, restore
from alphalab.portfolio.types import TransactionType

D = Decimal
OCTOBER, NOVEMBER = date(2025, 10, 7), date(2025, 11, 7)
TRADED, NOW, SETTLES, LATER = 10.0, 20.0, 100.0, 200.0
AGREED = FxMarginAgreement(
    dealer="Dealer",
    currency="USD",
    rates=(FxMarginRate("EUR", "USD", D("0.05"), D("0.03")),),
    netting=FxNetting.PAIR,
    threshold=D("10000"),
    dealer_threshold=None,
    minimum_transfer=D("5000"),
    rounding=D("1000"),
    close_out=FxCloseOut.NONE,
)


def at(rate: str, *others: FxRate) -> FxRates:
    return FxRates.of([FxRate("EUR", "USD", D(rate), NOW, "spot"), *others])


def account(*agreements: FxMarginAgreement, **stated: Any) -> PortfolioState:
    book = PortfolioState(
        account=Account(
            "ACC-MGN", "USD", "margined", 1.0, metadata={}, agreements=agreements, **stated
        )
    )
    return PortfolioEngine.apply_deposit(book, D("60000"), "USD", 1.0)


def bought(
    state: PortfolioState,
    quantity: str = "1000000",
    price: str = "1.1000",
    commission: str = "25.00",
    *,
    value_date: date = OCTOBER,
    settles_at: float = SETTLES,
    agreement: str | None = "Dealer",
    parts: tuple[tuple[str, Decimal], ...] = (("B", D("400000")), ("A", D("600000"))),
    forward: bool = True,
) -> PortfolioState:
    return PortfolioEngine.apply_fx_deal(
        state,
        "EURUSD-ASSET",
        D(quantity),
        D(price),
        D(commission),
        TRADED,
        "EUR",
        "USD",
        value_date=value_date,
        settles_at=settles_at,
        forward=forward,
        agreement=agreement,
        parts=parts,
    )


def post(state: PortfolioState, amount: str, agreement: FxMarginAgreement) -> PortfolioState:
    return PortfolioEngine.move_collateral(state, agreement, D(amount), NOW)


def position(state: PortfolioState, rates: FxRates, when: float = NOW) -> FxMarginPosition:
    (only,) = fx_margin_positions(state, rates, when)
    return only


# --------------------------------------------------------------------------- #
# What is required, and what moves
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("rate", "posted", "value", "initial", "maintenance", "due"),
    [
        ("1.1000", "0", "-25.00", "45025.00", "23025.00", "46000"),
        ("1.0900", "0", "-10025.00", "54525.00", "32725.00", "55000"),
        ("1.0900", "46000", "-10025.00", "54525.00", "32725.00", "0"),
        ("1.0500", "55000", "-50025.00", "92525.00", "71525.00", "38000"),
        ("1.1200", "55000", "19975.00", "26025.00", "3625.00", "-28000"),
        ("1.2000", "55000", "99975.00", "0.00", "0.00", "-55000"),
    ],
)
def test_what_is_required_and_moved_by_hand(
    rate: str, posted: str, value: str, initial: str, maintenance: str, due: str
) -> None:
    state = bought(account(AGREED))
    if D(posted):
        state = post(state, posted, AGREED)

    found = position(state, at(rate))

    assert found.value == D(value)
    assert found.initial == D(initial)
    assert found.maintenance == D(maintenance)
    assert found.posted == D(posted)
    assert found.due == D(due)
    assert found.exposures == (FxMarginExposure("EUR", "USD", None, D("1000000.00")),)


def test_the_dealer_posts_beyond_its_own_threshold() -> None:
    both = replace(AGREED, dealer_threshold=D("10000"))
    state = post(bought(account(both)), "55000", both)

    found = position(state, at("1.2000"))

    # 5% of 1,200,000 less the 99,975 gained: the account claims 39,975, and the
    # dealer owes it 29,975 of collateral.
    assert found.claim == D("-39975.00")
    assert found.initial == D("-29975.00")
    # From 55,000 posted to 29,975 held is 84,975, and a return is rounded down.
    assert found.due == D("-84000")
    held = PortfolioEngine.move_collateral(state, both, found.due, NOW)
    assert held.cash.posted == {"Dealer": D("-29000")}
    # The dealer's cash is there to use, and no balance moved.
    assert held.cash.available_cash("USD") - held.cash.balance("USD") == D("29000")
    assert position(held, at("1.2000")).due == 0


def test_a_call_is_rounded_up_a_return_down_and_a_small_one_not_made() -> None:
    assert collateral_transfer(AGREED, D("5000.01")) == D("6000")
    assert collateral_transfer(AGREED, D("4000.01")) == D("5000")  # as called: 5,000
    assert collateral_transfer(AGREED, D("4000.00")) == 0
    assert collateral_transfer(AGREED, D("-5999.99")) == D("-5000")
    assert collateral_transfer(AGREED, D("-4999.99")) == 0
    assert collateral_transfer(AGREED, D("0")) == 0
    cents = replace(AGREED, minimum_transfer=D("0"), rounding=D("0.01"))
    assert collateral_transfer(cents, D("0.01")) == D("0.01")


def test_a_shortfall_too_small_to_move_is_not_due() -> None:
    # At 1.0100 the maintenance requirement is 3% of 1,010,000 plus 90,025 lost
    # less 10,000: 110,325, and the initial one 130,525. With 126,000 posted
    # nothing is called; with 110,000 the call is 21,000.
    state = bought(account(AGREED))
    assert position(post(state, "126000", AGREED), at("1.0100")).due == 0
    assert position(post(state, "110000", AGREED), at("1.0100")).due == D("21000")
    # A maintenance rate equal to the initial: 4,000 short of it is under the minimum.
    tight = replace(AGREED, rates=(FxMarginRate("EUR", "USD", D("0.05"), D("0.05")),))
    short = post(bought(account(tight)), "126525", tight)
    assert position(short, at("1.0100")).maintenance == D("130525.00")
    assert position(short, at("1.0100")).due == 0


def test_a_requirement_is_rounded_once_to_the_cent_and_the_claim_is_not() -> None:
    # 333,333 euros at 1.09127 are 363,756.302910 dollars, for 366,691.30 owed: 2,934.997090
    # lost. 5% of them is 18,187.8151455 and 3% is 10,912.6890873.
    state = bought(account(AGREED), "333333", parts=())
    found = position(state, at("1.09127"))
    assert found.value == D("-2934.997090")
    assert found.claim == D("21122.8122355")
    assert (str(found.initial), str(found.maintenance)) == ("11122.81", "3847.69")


def test_everything_comes_back_once_no_deal_is_left_whatever_the_minimum() -> None:
    state = post(bought(account(AGREED)), "4000", AGREED)

    assert position(state, at("1.0900"), SETTLES - 1).unsettled
    settled = position(state, at("1.0900"), SETTLES)
    assert not settled.unsettled
    assert settled.exposures == () and settled.value == 0
    assert settled.due == D("-4000")  # below the 5,000 minimum, and returned
    returned = PortfolioEngine.move_collateral(state, AGREED, settled.due, SETTLES)
    assert returned.cash.posted == {}
    assert position(returned, at("1.0900"), SETTLES).due == 0


@pytest.mark.parametrize(
    ("netting", "exposures", "initial", "maintenance", "due"),
    [
        (FxNetting.PAIR, {None: "400000.00"}, "12800.00", "4080.00", "13000"),
        (
            FxNetting.VALUE_DATE,
            {OCTOBER: "1000000.00", NOVEMBER: "-600000.00"},
            "78200.00",
            "43320.00",
            "79000",
        ),
    ],
)
def test_what_offsets_what_is_the_agreements_to_state(
    netting: FxNetting,
    exposures: dict[date | None, str],
    initial: str,
    maintenance: str,
    due: str,
) -> None:
    stated = replace(AGREED, netting=netting)
    state = bought(account(stated), commission="0")
    # Sold after, and valued sooner: the exposures read by date, not by deal.
    state = bought(state, "-600000", "1.1050", "0", value_date=NOVEMBER, settles_at=LATER, parts=())

    found = position(state, at("1.0900"))

    # 10,000 lost on the one and 9,000 gained on the other, either way.
    assert found.value == D("-1000.00")
    assert {e.value_date: e.notional for e in found.exposures} == {
        dated: D(units) for dated, units in exposures.items()
    }
    assert [found.initial, found.maintenance, found.due] == [D(initial), D(maintenance), D(due)]


def test_the_exposures_are_read_in_the_order_of_the_rates_and_then_by_date() -> None:
    stated = replace(
        AGREED,
        rates=(
            FxMarginRate("GBP", "USD", D("0.10"), D("0.05")),
            FxMarginRate("EUR", "USD", D("0.05"), D("0.03")),
        ),
        netting=FxNetting.VALUE_DATE,
    )
    state = bought(account(stated), value_date=NOVEMBER, settles_at=LATER)
    state = bought(state)
    state = PortfolioEngine.apply_fx_deal(
        state,
        "GBPUSD-ASSET",
        D("-10"),
        D("1.30"),
        D("0"),
        TRADED,
        "GBP",
        "USD",
        value_date=OCTOBER,
        settles_at=SETTLES,
        forward=True,
        agreement="Dealer",
    )

    found = position(state, at("1.0900", FxRate("GBP", "USD", D("1.30"), NOW, "spot")))

    assert [(e.base, e.value_date) for e in found.exposures] == [
        ("GBP", OCTOBER),
        ("EUR", OCTOBER),
        ("EUR", NOVEMBER),
    ]


# --------------------------------------------------------------------------- #
# One value: what the account's equity holds for the deals
# --------------------------------------------------------------------------- #

FACE = ForwardValuationPolicy(
    ForwardInterpolation.LINEAR, discounted=False, deliverable=False, max_age_seconds=None
)
RUPEES = replace(
    AGREED,
    rates=(FxMarginRate("USD", "INR", D("0.10"), D("0.06")),),
    threshold=D("0"),
    minimum_transfer=D("0"),
    rounding=D("1"),
)
INR = FxRate("INR", "USD", D("0.0119"), NOW, "spot")


def curve(rate: str) -> FxForwardCurve:
    return FxForwardCurve.of(
        "USD", "INR", {date(2025, 9, 1): D(rate), OCTOBER: D(rate)}, NOW, "a dealer"
    )


def ndf(state: PortfolioState, commission: str = "0") -> PortfolioState:
    return PortfolioEngine.apply_ndf_deal(
        state,
        "USDINR-ASSET",
        D("1000000"),
        D("83.50"),
        D(commission),
        TRADED,
        "USD",
        "INR",
        "USD",
        value_date=OCTOBER,
        settles_at=SETTLES,
        fixes_on=date(2025, 10, 3),
        agreement="Dealer",
        parts=(("S", D("1000000")),),
    )


def test_an_ndf_is_margined_at_what_its_policy_values_it_at_until_it_is_fixed() -> None:
    state = ndf(account(RUPEES, forwards=FACE))
    rates = FxRates.of([INR], forwards=[curve("84.20")])

    dealt = position(state, rates)

    # 700,000 INR at 84.20 is 8,313.54 USD, which equity holds and margin counts.
    assert dealt.value == D("8313.54")
    assert dealt.value == NAVCalculator.of(state, "USD", rates, NOW) - D("60000")
    assert dealt.initial == D("100000.00") - D("8313.54")
    assert dealt.maintenance == D("60000.00") - D("8313.54")
    assert dealt.due == D("91687")

    state = PortfolioEngine.move_collateral(state, RUPEES, dealt.due, NOW)
    deal = state.ledger.transactions[-2]
    fixed = PortfolioEngine.fix_ndf(state, deal, D("84.00"), "a fixing", 30.0, 30.0)
    after = position(fixed, rates, 30.0)

    # Fixed at 84.00 it owes the account 500,000 / 84.00 = 5,952.38, and nothing
    # is left to margin: the collateral comes back while the amount is pending.
    assert after.exposures == () and after.unsettled
    assert after.value == D("5952.38")
    assert after.due == D("-91687")
    assert all(entry.agreement == "Dealer" for entry in fixed.unsettled)
    # The fixing's own leg names the agreement, live and from the ledger alike.
    assert fixed.ledger.transactions[-1].metadata[FX_AGREEMENT] == "Dealer"
    assert pending_from(fixed.ledger.transactions) == fixed.unsettled


def test_a_lost_fixing_is_still_covered_until_it_settles() -> None:
    state = ndf(account(RUPEES, forwards=FACE))
    deal = state.ledger.transactions[-1]
    fixed = PortfolioEngine.fix_ndf(state, deal, D("80.00"), "a fixing", 30.0, 30.0)

    after = position(fixed, FxRates.of([INR]), 30.0)

    # 3,500,000 INR against it at 80.00: 43,750.00 USD, still to be paid.
    assert after.value == D("-43750.00")
    assert [after.initial, after.maintenance, after.due] == [D("43750.00")] * 2 + [D("43750")]


def test_a_deliverable_is_margined_at_the_forward_only_when_its_policy_values_it() -> None:
    curves = FxForwardCurve.of("EUR", "USD", {OCTOBER: D("1.1050")}, NOW, "a dealer")
    rates = FxRates.of([FxRate("EUR", "USD", D("1.0900"), NOW, "spot")], forwards=[curves])
    exact = replace(FACE, interpolation=ForwardInterpolation.EXACT)

    # At spot, two pending amounts: 1,090,000 - 1,100,000 - 25.
    at_spot = position(bought(account(AGREED, forwards=exact)), rates)
    assert at_spot.value == D("-10025.00")
    # At its value date's forward: 1,000,000 x 0.0050, less the commission.
    valued = bought(account(AGREED, forwards=replace(exact, deliverable=True)))
    assert position(valued, rates).value == D("4975.00")


def test_collateral_in_another_currency_is_converted_at_the_supplied_rates() -> None:
    yen = replace(
        AGREED,
        currency="JPY",
        threshold=D("1000000"),
        minimum_transfer=D("0"),
        rounding=D("100000"),
    )
    state = bought(account(yen))
    rates = at(
        "1.0900",
        FxRate("EUR", "JPY", D("160"), NOW, "spot"),
        FxRate("USD", "JPY", D("146"), NOW, "spot"),
    )

    found = position(state, rates)

    # 1,000,000 x 160 - 1,100,025 x 146; then 5% and 3% of 160,000,000.
    assert found.value == D("-603650")
    assert found.initial == D("8000000") + D("603650") - D("1000000")
    assert found.maintenance == D("4800000") + D("603650") - D("1000000")
    assert found.due == D("7700000")
    # Nothing is triangulated: without a rate to the yen it cannot be known.
    with pytest.raises(MissingRateError):
        fx_margin_positions(state, at("1.0900"), NOW)


def test_each_agreement_reads_its_own_deals() -> None:
    other = replace(
        AGREED, dealer="Other", rates=(FxMarginRate("GBP", "USD", D("0.10"), D("0.10")),)
    )
    state = post(bought(account(AGREED, other)), "46000", AGREED)

    first, second = fx_margin_positions(state, at("1.0900"), NOW)

    assert (first.agreement, first.posted, first.unsettled) == (AGREED, D("46000"), True)
    assert (second.agreement, second.posted, second.unsettled) == (other, D("0"), False)
    assert (second.value, second.due, second.exposures) == (D("0"), D("0"), ())
    assert fx_margin_positions(account(), at("1.0900"), NOW) == ()


def test_each_agreement_values_its_own_deals_at_their_forwards() -> None:
    other = replace(
        AGREED, dealer="Other", rates=(FxMarginRate("GBP", "USD", D("0.10"), D("0.10")),)
    )
    curves = [
        FxForwardCurve.of(base, "USD", {OCTOBER: D(rate)}, NOW, "a dealer")
        for base, rate in (("EUR", "1.1050"), ("GBP", "1.3200"))
    ]
    spot = [FxRate("EUR", "USD", D("1.0900"), NOW, "spot")]
    pound = FxRate("GBP", "USD", D("1.3100"), NOW, "spot")
    policy = replace(FACE, interpolation=ForwardInterpolation.EXACT, deliverable=True)
    state = PortfolioEngine.apply_fx_deal(
        bought(account(AGREED, other, forwards=policy)),
        "GBPUSD-ASSET",
        D("500000"),
        D("1.3000"),
        D("25.00"),
        TRADED,
        "GBP",
        "USD",
        value_date=OCTOBER,
        settles_at=SETTLES,
        forward=True,
        agreement="Other",
        parts=(("A", D("500000")),),
    )

    first, second = fx_margin_positions(state, FxRates.of([*spot, pound], forwards=curves), NOW)

    # 1,000,000 x (1.1050 - 1.1000) and 500,000 x (1.3200 - 1.3000), less 25.00 each.
    assert (first.value, second.value) == (D("4975.00"), D("9975.00"))


# --------------------------------------------------------------------------- #
# The booking: owed, not paid for
# --------------------------------------------------------------------------- #


def test_a_covered_forward_is_owed_whole_and_names_its_agreement() -> None:
    before = account(AGREED)

    state = bought(before)

    # 60,000 of cash, and 1,100,025.00 owed in October: nothing is refused.
    assert state.cash.balance("USD") == D("60000") - D("1100025.00")
    assert state.cash.balance("EUR") == D("1000000.00")
    assert state.cash.reserved.get("USD", D("0")) == 0
    base, quote = state.ledger.transactions[-2:]
    assert base.metadata[FX_AGREEMENT] == quote.metadata[FX_AGREEMENT] == "Dealer"
    assert base.metadata[FX_PARTS] == {"B": "400000", "A": "600000"}
    assert FX_PARTS not in quote.metadata
    held, owed = state.unsettled
    assert held.agreement == owed.agreement == "Dealer"
    assert held.parts == (("A", D("600000")), ("B", D("400000"))) and owed.parts == ()
    assert held.forward is not None and owed.forward is None
    assert pending_from(state.ledger.transactions) == state.unsettled
    # Settled cash has not moved, and an account that states nothing pays for it.
    assert PortfolioEngine.cash_position(state, "USD", NOW).settled == D("60000")
    with pytest.raises(InsufficientFundsError):
        bought(account(), agreement=None, parts=())


def test_a_covered_forward_is_booked_as_any_other_but_for_what_it_records() -> None:
    funded = PortfolioEngine.apply_deposit(account(AGREED), D("2000000"), "USD", 1.0)
    covered, paid = bought(funded), bought(funded, agreement=None, parts=())

    assert covered.cash == paid.cash and covered.commission_paid == paid.commission_paid
    assert [e for e in covered.events if isinstance(e, FxDealBooked)] == [
        e for e in paid.events if isinstance(e, FxDealBooked)
    ]
    stated = {FX_AGREEMENT, FX_PARTS, "forward_base", "forward_quote", "forward_quote_cash"}
    for one, other in zip(
        covered.ledger.transactions[-2:], paid.ledger.transactions[-2:], strict=True
    ):
        assert set(one.metadata) - set(other.metadata) <= stated
        assert set(other.metadata) <= set(one.metadata)


def test_a_covered_ndfs_commission_is_owed_and_a_rebate_received() -> None:
    state = ndf(account(RUPEES, forwards=FACE), commission="500")
    assert state.cash.balance("INR") == D("-500.00")
    (entry,) = state.unsettled
    assert entry.agreement == "Dealer" and entry.cash == D("-500.00")
    assert entry.parts == (("S", D("1000000")),)

    rebated = ndf(account(RUPEES, forwards=FACE), commission="-500")
    assert rebated.cash.balance("INR") == D("500.00")


def test_a_spot_deal_is_never_under_an_agreement() -> None:
    before = account(AGREED)
    with pytest.raises(InvalidTransactionError, match="a spot deal is paid for"):
        bought(before, forward=False)
    assert before.unsettled == ()


# --------------------------------------------------------------------------- #
# Collateral: posted beside the cash
# --------------------------------------------------------------------------- #


def test_posting_moves_no_balance_and_no_equity_only_what_may_be_spent() -> None:
    state = bought(account(AGREED))
    rates = at("1.0900")

    posted = post(state, "55000", AGREED)

    assert posted.cash.balances == state.cash.balances
    assert NAVCalculator.of(posted, "USD", rates, NOW) == NAVCalculator.of(state, "USD", rates, NOW)
    assert posted.cash.posted == {"Dealer": D("55000")}
    assert posted.cash.reserved["USD"] == D("55000")
    assert state.cash.available_cash("USD") - posted.cash.available_cash("USD") == D("55000")
    before = PortfolioEngine.cash_position(state, "USD", NOW)
    after = PortfolioEngine.cash_position(posted, "USD", NOW)
    assert (before.settled, after.settled) == (D("60000"), D("5000"))
    assert before.available - after.available == D("55000")
    assert (before.posted, after.posted) == (D("0"), D("55000"))
    assert PortfolioEngine.cash_position(posted, "EUR", NOW).posted == 0
    moved = posted.ledger.transactions[-1]
    assert (moved.type, moved.asset_id) == (TransactionType.COLLATERAL, "CASH")
    assert (moved.quantity, moved.price, moved.currency) == (D("55000"), D("1"), "USD")
    assert moved.metadata == {FX_AGREEMENT: "Dealer"}
    assert posted.events[-1] == CollateralMoved(
        NOW, "ACC-MGN", "Dealer", D("55000"), "USD", D("55000")
    )

    returned = post(posted, "-55000", AGREED)
    assert returned.cash.posted == {} and returned.cash.reserved["USD"] == 0
    assert returned.cash.available_cash("USD") == state.cash.available_cash("USD")
    assert returned.events[-1] == CollateralMoved(
        NOW, "ACC-MGN", "Dealer", D("-55000"), "USD", D("0")
    )


def test_what_is_posted_survives_every_other_move_of_cash() -> None:
    state = post(account(AGREED), "20000", AGREED)

    state = PortfolioEngine.apply_deposit(state, D("10"), "USD", 30.0)
    state = PortfolioEngine.apply_withdrawal(state, D("5"), "USD", 30.0)
    reserved = state.cash.reserve(D("100"), "USD").release(D("40"), "USD").settle(D("-1"), "USD")

    assert reserved.posted == {"Dealer": D("20000")}
    assert reserved.reserved["USD"] == D("20060")
    # And it is not there to withdraw.
    with pytest.raises(InsufficientFundsError, match="Available: 40005"):
        PortfolioEngine.apply_withdrawal(state, D("40006"), "USD", 30.0)


@pytest.mark.parametrize(
    ("amount", "why"),
    [
        ("0", "more or less than none"),
        ("0.001", "minor units"),
        ("1000.005", "minor units"),
        ("NaN", "finite"),
        ("Infinity", "finite"),
    ],
)
def test_a_transfer_that_moves_nothing_countable_is_refused(amount: str, why: str) -> None:
    with pytest.raises(InvalidTransactionError, match=why):
        post(account(AGREED), amount, AGREED)


def test_a_transfer_is_under_one_of_the_accounts_own_agreements() -> None:
    with pytest.raises(InvalidTransactionError, match="no margin agreement with Dealer on these"):
        post(account(AGREED), "1000", replace(AGREED, threshold=D("0")))
    with pytest.raises(InvalidTransactionError, match="no margin agreement with Dealer"):
        post(account(), "1000", AGREED)


def test_what_several_dealers_hold_of_one_currency_adds_up() -> None:
    other = replace(
        AGREED, dealer="Other", rates=(FxMarginRate("GBP", "USD", D("0.10"), D("0.10")),)
    )
    euros = replace(
        other, dealer="Third", currency="EUR", rates=(FxMarginRate("AUD", "NZD", D(0), D(0)),)
    )
    stated = (AGREED, other, euros)
    held = {"Dealer": D("55000"), "Other": D("-7000"), "Third": D("900")}

    assert posted_in(stated, held, "USD") == D("48000")
    assert posted_in(stated, held, "EUR") == D("900")
    assert posted_in(stated, {}, "USD") == 0
    assert posted_in((), held, "USD") == 0


# --------------------------------------------------------------------------- #
# The agreement is stated whole
# --------------------------------------------------------------------------- #


def test_an_agreement_has_no_defaults_and_says_itself_in_a_sentence() -> None:
    with pytest.raises(TypeError):
        FxMarginAgreement()  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        FxMarginRate("EUR", "USD", D("0.05"))  # type: ignore[call-arg]

    assert AGREED.statement == (
        "FX forwards margined by Dealer in USD: EUR/USD at 0.05 initial and 0.03 maintenance, "
        "netted within a pair, beyond 10000, at least 5000 a transfer in multiples of 1000; the "
        "dealer posts nothing; nothing is dealt on an unpaid call; terms declared by the caller, "
        "not verified against a dealer"
    )
    other = replace(
        AGREED,
        netting=FxNetting.VALUE_DATE,
        dealer_threshold=D("250000"),
        close_out=FxCloseOut.REDUCE,
    )
    assert "within a pair and value date" in other.statement
    assert "the dealer posts beyond 250000; an unpaid call reduces the deals" in other.statement
    assert (
        "an unpaid call offsets every deal" in replace(AGREED, close_out=FxCloseOut.ALL).statement
    )


@pytest.mark.parametrize(
    ("fields", "why"),
    [
        ({"dealer": " "}, "dealer is named"),
        ({"currency": ""}, "collateral currency is named"),
        ({"rates": ()}, "states an FxMarginRate for each pair"),
        ({"rates": (("EUR", "USD"),)}, "states an FxMarginRate for each pair"),
        ({"netting": "pair"}, "states its netting as an FxNetting"),
        ({"close_out": "none"}, "states its close-out as an FxCloseOut"),
        ({"threshold": D("-1")}, "threshold is a finite Decimal of at least zero"),
        ({"threshold": 0}, "threshold is a finite Decimal of at least zero"),
        ({"dealer_threshold": D("-1")}, "threshold for the dealer is a finite Decimal"),
        ({"minimum_transfer": D("NaN")}, "minimum transfer is a finite Decimal"),
        ({"rounding": D("0")}, "rounding is more than zero"),
        ({"rounding": D("-1")}, "rounding is a finite Decimal"),
        (
            {
                "rates": (
                    FxMarginRate("EUR", "USD", D(0), D(0)),
                    FxMarginRate("USD", "EUR", D(0), D(0)),
                )
            },
            "covers USD/EUR twice",
        ),
    ],
)
def test_an_agreement_that_does_not_state_its_terms_is_refused(
    fields: dict[str, Any], why: str
) -> None:
    with pytest.raises(PortfolioError, match=why):
        replace(AGREED, **fields)


@pytest.mark.parametrize(
    ("terms", "why"),
    [
        (("EUR", "EUR", D("0.05"), D("0.03")), "for two currencies"),
        (("", "USD", D("0.05"), D("0.03")), "base currency is named"),
        (("EUR", " ", D("0.05"), D("0.03")), "quote currency is named"),
        (("EUR", "USD", D("-0.05"), D("0")), "initial margin rate is a finite Decimal"),
        (("EUR", "USD", 0.05, D("0")), "initial margin rate is a finite Decimal"),
        (("EUR", "USD", D("0.05"), D("NaN")), "maintenance margin rate is a finite Decimal"),
        (("EUR", "USD", D("0.03"), D("0.05")), "above its initial rate"),
    ],
)
def test_a_rate_that_could_not_margin_a_pair_is_refused(terms: Any, why: str) -> None:
    with pytest.raises(PortfolioError, match=why):
        FxMarginRate(*terms)


def test_an_account_states_one_agreement_a_dealer_and_a_pair() -> None:
    same = replace(AGREED, rates=(FxMarginRate("GBP", "USD", D(0), D(0)),))
    with pytest.raises(PortfolioError, match="two margin agreements with Dealer"):
        account(AGREED, same)
    turned = replace(AGREED, dealer="Other", rates=(FxMarginRate("USD", "EUR", D(0), D(0)),))
    with pytest.raises(PortfolioError, match="Dealer and Other both cover USD/EUR"):
        account(AGREED, turned)
    with pytest.raises(PortfolioError, match="are FxMarginAgreement"):
        account("Dealer")  # type: ignore[arg-type]
    fine = replace(AGREED, rounding=D("0.001"))
    with pytest.raises(PortfolioError, match="finer than the currency's minor unit"):
        account(fine)
    # Fine enough where the account says the currency has that unit.
    thousandths = Account(
        "A",
        "USD",
        "n",
        1.0,
        currency_units=CurrencyUnits({"USX": 3}),
        agreements=(replace(fine, currency="USX"),),
    )
    assert thousandths.agreements[0].rounding == D("0.001")


def test_a_pair_is_covered_as_it_is_quoted_and_by_one_agreement() -> None:
    held = account(AGREED).account
    assert held.agreement_for("EUR", "USD") is AGREED
    assert held.agreement_for("USD", "EUR") is None
    assert held.agreement_for("GBP", "USD") is None
    assert account().account.agreement_for("EUR", "USD") is None
    # A list is kept as a tuple, so the account is the value it is written as.
    listed = Account("A", "USD", "n", 1.0, agreements=[AGREED])  # type: ignore[arg-type]
    assert listed.agreements == (AGREED,)


@pytest.mark.parametrize(
    ("dealer_threshold", "claim", "required", "covered"),
    [
        (None, "25000", "15000", "25000"),
        (None, "10000", "0", "10000"),
        (None, "-90000", "0", "10000"),
        ("4000", "-90000", "-86000", "-90000"),
        ("4000", "-3000", "0", "10000"),
    ],
)
def test_the_claim_collateral_covers_is_the_requirement_read_backwards(
    dealer_threshold: str | None, claim: str, required: str, covered: str
) -> None:
    stated = replace(
        AGREED, dealer_threshold=None if dealer_threshold is None else D(dealer_threshold)
    )

    assert stated.requirement(D(claim)) == D(required)
    # The most that may be claimed and require no more than that.
    assert stated.covered_by(D(required)) == D(covered)
    assert stated.requirement(stated.covered_by(D(required))) == D(required)
    assert stated.requirement(stated.covered_by(D(required)) + D("0.01")) > D(required)


# --------------------------------------------------------------------------- #
# Written and read back
# --------------------------------------------------------------------------- #


def test_a_margined_book_reads_back_equal_from_json() -> None:
    both = replace(AGREED, dealer_threshold=D("10000"), close_out=FxCloseOut.REDUCE)
    state = post(bought(account(both)), "55000", both)

    payload = deserialize(serialize(capture(state)))

    assert payload["schema_version"] == 6 and payload["posted"] == {"Dealer": "55000.00"}
    assert payload["account"]["agreements"][0]["close_out"] == "reduce"
    assert "forwards" not in payload["account"]
    back = restore(from_primitives(payload))
    assert back == state
    assert back.unsettled == state.unsettled and back.cash.posted == state.cash.posted
    assert position(back, at("1.0900")) == position(state, at("1.0900"))
    assert serialize(capture(back)) == serialize(capture(state))


def test_an_account_that_states_none_writes_no_word_of_it() -> None:
    funded = PortfolioEngine.apply_deposit(account(), D("2000000"), "USD", 1.0)
    state = bought(funded, agreement=None, parts=())

    written = serialize(capture(state))

    payload = deserialize(written)
    assert payload["schema_version"] == 5
    assert "posted" not in payload and "agreements" not in payload["account"]
    assert all(word not in written for word in ("agreement", "fx_parts", "posted"))


def _changed(payload: Any, path: tuple[Any, ...], value: Any) -> Any:
    parent = payload
    for step in path[:-1]:
        parent = parent[step]
    parent[path[-1]] = value
    return payload


FIRST = ("account", "agreements", 0)


@pytest.mark.parametrize(
    ("path", "value", "why"),
    [
        (("schema_version",), 5, "is written at version 6"),
        (("posted",), {"Nobody": "1"}, r"posted names \['Nobody'\]"),
        (("posted",), {"Dealer": "55000.01"}, r"reserved\[USD\] does not count the 55000.01 USD"),
        (("posted",), {"Dealer": "NaN"}, "posted"),
        (("posted",), [1], "posted"),
        (("account", "agreements"), "Dealer", "account.agreements"),
        ((*FIRST, "netting"), "both", r"agreements\[0\].netting"),
        ((*FIRST, "close_out"), 1, r"agreements\[0\].close_out"),
        ((*FIRST, "threshold"), "-1", r"agreements\[0\] is not a margin agreement"),
        ((*FIRST, "rates"), [], r"agreements\[0\] is not a margin agreement"),
        ((*FIRST, "rates", 0, "initial"), "0.01", r"agreements\[0\] is not a margin agreement"),
        ((*FIRST, "rates", 0, "base"), 7, r"agreements\[0\].rates\[0\].base"),
        ((*FIRST, "rates", 0), "EUR/USD", r"agreements\[0\].rates\[0\]"),
        ((*FIRST, "rounding"), None, r"agreements\[0\].rounding"),
    ],
)
def test_a_damaged_agreement_or_posting_is_refused_by_name(
    path: tuple[Any, ...], value: Any, why: str
) -> None:
    payload = deserialize(serialize(capture(post(bought(account(AGREED)), "55000", AGREED))))

    with pytest.raises(StateDecodeError, match=why):
        from_primitives(_changed(payload, path, value))


def test_two_agreements_with_one_dealer_are_refused_on_reading_too() -> None:
    payload = deserialize(serialize(capture(post(bought(account(AGREED)), "55000", AGREED))))
    payload["account"]["agreements"].append(payload["account"]["agreements"][0])

    with pytest.raises(StateDecodeError, match="two margin agreements with Dealer"):
        from_primitives(payload)
