"""A holder turns a holding into what it stands for, and back (V45-F32, ADR-0111).

A convertible bond into its shares, a depositary receipt into the share, a fund's units into
their basket: each is the holder's own right, at the instant it chooses. Until v4.5 only an issuer
could exchange a holding, on a day stated before the run, so an arbitrage between the two could
be opened and never closed the way it is meant to be. Every figure below is worked out by hand.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import date, time
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import RunSchedule
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives as replay_from_primitives
from alphalab.backtesting.schedule import Funding, ScheduledExchange, ScheduledSplit
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.conventions.settlement import SettlementBasis, SettlementRule
from alphalab.core.enums import AssetType
from alphalab.data.calendar import MarketCalendar, SessionWindow
from alphalab.execution.policy import FillTiming
from alphalab.instrument.conversion import (
    ConversionComponent,
    ConversionTerms,
    conversion_from_primitives,
    conversion_to_primitives,
)
from alphalab.instrument.exceptions import InstrumentInputError
from alphalab.instrument.membership import (
    HistoricalUniverse,
    MembershipChange,
    MembershipKind,
)
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import register_universe
from alphalab.instrument.revision import TermsRevision
from alphalab.instrument.snapshot import capture, from_primitives, restore
from alphalab.lifecycle import digest_run
from alphalab.market.bar import Bar, TimeFrame
from alphalab.persistence import deserialize, serialize
from alphalab.portfolio.corporate_actions import ExchangeLeg, HoldingExchange, Split
from alphalab.portfolio.fx import FxRate
from alphalab.runtime import VenueCalendars
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.runtime.run import RunConfig, RunState
from alphalab.strategy.events import ConversionRefused, Intent, IntentKind
from alphalab.strategy.protocol import BaseStrategy
from alphalab.strategy.runtime import create_runtime, start_strategy
from alphalab.strategy.state import RuntimeState
from tests.integration.families import book, through_every_driver
from tests.integration.harness import registry_of
from tests.regression.v4_2_1_workloads import Inputs

D = Decimal
CASH = InstrumentEconomics(D(1), SettlementModel.CASH_EQUITY)


def _share(name: str, currency: str = "USD", **stated: Any) -> InstrumentRecord:
    return InstrumentRecord(
        name, AssetType.EQUITY, "XSYN", currency, **{"economics": CASH, **stated}
    )


def _into(*parts: tuple[InstrumentRecord, str], **stated: Any) -> ConversionTerms:
    return ConversionTerms(
        tuple(ConversionComponent(record.asset_id, D(units)) for record, units in parts), **stated
    )


def _buy(record: InstrumentRecord, size: str) -> Intent:
    return Intent("", record.asset_id, D(size))


def _convert(record: InstrumentRecord, units: str) -> Intent:
    return Intent("", record.asset_id, D(units), kind=IntentKind.CONVERT)


class _Says(BaseStrategy):
    def __init__(self, name: str, plan: Mapping[int, Sequence[Intent]]) -> None:
        self._name, self._plan, self._seen = name, plan, 0

    def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
        self._seen += 1
        return tuple(
            replace(each, strategy_id=self._name, timestamp=event.timestamp)
            for each in self._plan.get(self._seen, ())
        )

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return self._seen

    def restore_state(self, payload: Any, version: int) -> None:
        self._seen = payload


def _inputs(
    records: Sequence[InstrumentRecord],
    prices: Sequence[Sequence[str]],
    plan: Mapping[int, Sequence[Intent]],
    *,
    second: Mapping[int, Sequence[Intent]] | None = None,
    schedule: RunSchedule | None = None,
    configure: Callable[[RunConfig], RunConfig] = lambda config: config,
    step: float = 60.0,
) -> Inputs:
    data = [
        Bar(r.asset_id, step * n, *(D(p),) * 4, D(10**7), None, None, TimeFrame.parse("1m"))
        for n, row in enumerate(prices, 1)
        for r, p in zip(records, row, strict=True)
    ]
    plans = {"A": plan} if second is None else {"A": plan, "B": second}
    return book(
        records, data, lambda: {name: _Says(name, held) for name, held in plans.items()},
        capital=dict.fromkeys(plans, D(10**6)), subscriptions=("slices",),
        timing=FillTiming.NEXT_EVENT, schedule=schedule or RunSchedule(), configure=configure,
    )  # fmt: skip


def _why(run: RunState) -> list[str]:
    return [e.reason for e in run.pipeline.strategy.events if isinstance(e, ConversionRefused)]


def _book(run: RunState) -> dict[str, tuple[str, str]]:
    """What is held, by symbol: how many units, and what they cost."""

    registry = run.config.pipeline.instruments
    assert registry is not None
    held = {}
    for asset_id, position in run.pipeline.portfolio.positions.items():
        record = registry.record_for(asset_id)
        assert record is not None
        held[record.symbol] = (f"{position.quantity.normalize():f}", f"{position.basis:.2f}")
    return held


def _realized(run: RunState, currency: str = "USD") -> str:
    return f"{run.pipeline.portfolio.realized_pnl.get(currency, D(0)):.2f}"


# --------------------------------------------------------------------------- #
# A convertible bond
# --------------------------------------------------------------------------- #

STOCK = _share("STOCK")
#: A thousand of face, quoted in hundredths of it, converted into 25 shares: at 40.00 a share.
BOND = InstrumentRecord(
    "CB", AssetType.BOND, "XSYN", "USD",
    economics=InstrumentEconomics(D(10), SettlementModel.CASH_EQUITY),
    conversion=_into((STOCK, "25")),
)  # fmt: skip


def test_a_convertible_bond_becomes_its_shares_at_what_it_cost() -> None:
    """Ten bonds at 102 cost 10,200, and are 250 shares that cost as much: worth 10,500 at 42.

    Nothing is gained or lost by converting; what the shares are worth beyond it is unrealized.
    """

    prices = [("102", "42")] * 4
    run = through_every_driver(
        _inputs((BOND, STOCK), prices, {1: [_buy(BOND, "10")], 3: [_convert(BOND, "10")]})
    )
    assert _book(run) == {"STOCK": ("250", "10200.00")}
    assert _realized(run) == "0.00"
    cash = run.pipeline.portfolio.cash.available_cash("USD")
    assert run.pipeline.portfolio_snapshots[-1].total_equity - cash == 10_500
    held = run.pipeline.allocation.strategy_positions
    assert held is not None
    assert dict(held["A"]) == {STOCK.asset_id: D(250)}


def test_shares_sold_short_against_a_bond_are_covered_by_converting_it() -> None:
    """Long ten bonds and short 250 shares at 42: converted, the book is flat, and 300 better."""

    plan = {1: [_buy(BOND, "10"), _buy(STOCK, "-250")], 3: [_convert(BOND, "10")]}
    run = through_every_driver(_inputs((BOND, STOCK), [("102", "42")] * 4, plan))
    assert _book(run) == {}
    assert _realized(run) == "300.00"


@pytest.mark.parametrize(
    ("short", "left", "realized"),
    [("-100", ("150", "6120.00"), "120.00"), ("-400", ("-150", "6300.00"), "300.00")],
)
def test_the_short_is_covered_as_far_as_the_shares_go(
    short: str, left: tuple[str, str], realized: str
) -> None:
    """At 40.80 a share: 100 sold at 42.00 make 1.20 each, and so do 250 of 400."""

    plan = {1: [_buy(BOND, "10"), _buy(STOCK, short)], 3: [_convert(BOND, "10")]}
    run = through_every_driver(_inputs((BOND, STOCK), [("102", "42")] * 4, plan))
    assert _book(run) == {"STOCK": left}
    assert _realized(run) == realized
    cover = run.pipeline.trade_records[-1]
    assert (cover.realized_pnl, cover.notional_value) == (D(realized), D(10_200))
    assert [each.strategy_id for each in cover.contributions] == ["A"]


def test_one_strategys_shares_meet_anothers_short_in_the_account_and_not_in_their_own() -> None:
    mine = {1: [_buy(BOND, "10")], 3: [_convert(BOND, "10")]}
    run = through_every_driver(
        _inputs((BOND, STOCK), [("102", "42")] * 4, mine, second={1: [_buy(STOCK, "-250")]})
    )
    assert _book(run) == {}
    held = run.pipeline.allocation.strategy_positions
    assert held is not None
    assert {who: dict(own) for who, own in held.items()} == {
        "A": {STOCK.asset_id: D(250)}, "B": {STOCK.asset_id: D(-250)}
    }  # fmt: skip


def test_part_of_a_share_is_paid_for_and_the_window_is_kept() -> None:
    """A bond of 24.5 shares: one gives 24 and half of 42.00, and none is given after it closes."""

    odd = replace(BOND, conversion=_into((STOCK, "24.5"), opens=100.0, closes=200.0))

    def whole(config: RunConfig) -> RunConfig:
        rules = replace(config.pipeline.allocation_constraints, enforce_integer_quantities=True)
        return replace(config, pipeline=replace(config.pipeline, allocation_constraints=rules))

    plan = {
        1: [_buy(odd, "3"), _convert(odd, "1")],
        3: [_convert(odd, "1")],
        4: [_convert(odd, "1")],
    }
    run = through_every_driver(_inputs((odd, STOCK), [("102", "42")] * 5, plan, configure=whole))
    assert {name: units for name, (units, _) in _book(run).items()} == {"CB": "2", "STOCK": "24"}
    early, late = _why(run)
    assert "from 100.0 to 200.0" in early and "not at 240.0" in late
    # 1,020 bought 24.5 shares: the half cost 20.816 and is paid 21.00.
    assert _realized(run) == "0.18"


# --------------------------------------------------------------------------- #
# A depositary receipt, both ways
# --------------------------------------------------------------------------- #

HOME = _share("HOME", "HKD")
RECEIPT = _share("ADR", conversion=_into((HOME, "2"), fee_per_unit=D("0.05"), both_ways=True))
#: Stated both ways round: a run turns no rate about that it was not given.
RATES = [FxRate("HKD", "USD", D("0.125"), 1.0, "test"), FxRate("USD", "HKD", D(8), 1.0, "test")]


def _two_currencies(config: RunConfig) -> RunConfig:
    held = config.pipeline
    budget = held.budget.in_currency("USD")
    return replace(config, pipeline=replace(held, also_settles=frozenset({"HKD"}), budget=budget))


def test_a_receipt_is_cancelled_for_its_shares_in_their_own_currency() -> None:
    """A hundred at 10.00 are 200 shares that cost 1,000 dollars, or 8,000 at 8.00 to the dollar."""

    schedule = RunSchedule.of(rates=RATES)
    plan = {1: [_buy(RECEIPT, "100")], 3: [_convert(RECEIPT, "100")]}
    run = through_every_driver(
        _inputs((RECEIPT, HOME), [("10", "41")] * 4, plan, schedule=schedule,
                configure=_two_currencies)
    )  # fmt: skip
    assert _book(run) == {"HOME": ("200", "8000.00")}
    assert _realized(run) == "-5.00"  # five cents on each


def test_shares_are_deposited_for_receipts_that_are_dearer() -> None:
    """Shares at 40.00 are 5.00 dollars, so a receipt is worth 10.00 and trades at 10.50.

    200 are bought for 1,000 dollars' worth, deposited for a hundred receipts, and sold for 1,050:
    50 less the 5 it costs.
    """

    schedule = RunSchedule.of(rates=RATES, fundings=[Funding(D(8000), "HKD", 2.0)])
    plan = {
        1: [_buy(HOME, "200")], 3: [_convert(RECEIPT, "-100")], 4: [_buy(RECEIPT, "-100")]
    }  # fmt: skip
    run = through_every_driver(
        _inputs((RECEIPT, HOME), [("10.50", "40")] * 6, plan, schedule=schedule,
                configure=_two_currencies)
    )  # fmt: skip
    assert _book(run) == {}
    assert _realized(run) == "45.00"


# --------------------------------------------------------------------------- #
# A fund's units, and its basket
# --------------------------------------------------------------------------- #

ONE, TWO = _share("ONE"), _share("TWO")
#: A unit is 0.6 of ONE, 0.2 of TWO and 1.00 of cash, a thousand at a time, for 100 a time.
FUND = _share(
    "ETF",
    conversion=_into(
        (ONE, "0.6"), (TWO, "0.2"), cash_per_unit=D(1), fee=D(100), multiple=D(1000), both_ways=True
    ),
)


def test_units_are_redeemed_for_their_basket_and_its_cash() -> None:
    """2,000 units at 20.80, of a basket worth 21.00: 0.6 at 20, 0.2 at 40 and a dollar.

    The 41,600 they cost is carried by worth: 12/21 to ONE, 8/21 to TWO and 1/21 to the cash,
    which is 1,980.95 of cost for 2,000 paid. Sold, the basket makes 400 less the fee.
    """

    plan = {
        1: [_buy(FUND, "2000")], 3: [_convert(FUND, "2000")],
        4: [_buy(ONE, "-1200"), _buy(TWO, "-400")],
    }  # fmt: skip
    prices = [("20.80", "20", "40")] * 6
    inputs = _inputs((FUND, ONE, TWO), prices, {k: plan[k] for k in (1, 3)})
    held = through_every_driver(inputs)
    assert _book(held) == {"ONE": ("1200", "23771.43"), "TWO": ("400", "15847.62")}
    assert _realized(held) == "-80.95"  # 19.05 on the cash, and the fee
    sold = through_every_driver(_inputs((FUND, ONE, TWO), prices, plan))
    assert _book(sold) == {}
    assert _realized(sold) == "300.00"


def test_units_are_made_of_the_basket_and_sold_where_they_are_dearer() -> None:
    """The basket at 21.00 and the unit at 21.30: 1,000 made for 21,000 and sold for 21,300."""

    plan = {
        1: [_buy(ONE, "600"), _buy(TWO, "200")], 3: [_convert(FUND, "-1000")],
        4: [_buy(FUND, "-1000")],
    }  # fmt: skip
    prices = [("21.30", "20", "40")] * 6
    made = through_every_driver(_inputs((FUND, ONE, TWO), prices, {k: plan[k] for k in (1, 3)}))
    assert _book(made) == {"ETF": ("1000", "21000.00")}
    assert _realized(made) == "-100.00"
    sold = through_every_driver(_inputs((FUND, ONE, TWO), prices, plan))
    assert _book(sold) == {}
    assert _realized(sold) == "200.00"
    assert sold.pipeline.allocation.strategy_positions is not None
    assert not any(
        any(own.values()) for own in sold.pipeline.allocation.strategy_positions.values()
    )


def test_units_are_made_to_deliver_against_a_short_of_them() -> None:
    """Sold first at 21.30, the basket bought at 21.00, and one delivered against the other."""

    plan = {
        1: [_buy(FUND, "-1000"), _buy(ONE, "600"), _buy(TWO, "200")],
        3: [_convert(FUND, "-1000")],
    }
    run = through_every_driver(_inputs((FUND, ONE, TWO), [("21.30", "20", "40")] * 4, plan))
    assert _book(run) == {}
    assert _realized(run) == "200.00"


def test_a_run_saved_between_goes_on_to_the_same_result() -> None:
    plan = {
        1: [_buy(ONE, "600"), _buy(TWO, "200")], 3: [_convert(FUND, "-1000")],
        4: [_buy(FUND, "-1000")],
    }  # fmt: skip
    inputs = _inputs((FUND, ONE, TWO), [("21.30", "20", "40")] * 6, plan)
    whole = digest_run(inputs.uninterrupted()).result_id
    for after in range(3, 18, 3):
        text = serialize(capture_replay(inputs.paused(after)))
        resumed = inputs.resumed(replay_from_primitives(deserialize(text)))
        assert digest_run(resumed).result_id == whole, after


# --------------------------------------------------------------------------- #
# When it arrives, and what restates it
# --------------------------------------------------------------------------- #


_HOURS = (SessionWindow(time(9), time(17)),)
_CALENDAR = MarketCalendar("XSYN", "UTC", dict.fromkeys(range(5), _HOURS))
#: The bond, whose shares come two trading days after it is converted.
_LATER = replace(
    BOND, conversion=_into((STOCK, "25"), settles=SettlementRule(SettlementBasis.TRADING_DAYS, 2))
)
_MONDAY = (date(2026, 3, 2) - date(1970, 1, 1)).days * 86400.0 + 10 * 3600
_DAYS = [_MONDAY - 3 * 86400, *(_MONDAY + n * 86400 for n in range(4))]


def _over_days(plan: Mapping[int, Sequence[Intent]], records: int = 10) -> Inputs:
    """Ten bars, the bond's and the share's on each of five days: Friday, and Monday on."""

    def dated(config: RunConfig) -> RunConfig:
        pipeline = replace(config.pipeline, calendars=VenueCalendars({"XSYN": _CALENDAR}))
        return replace(config, pipeline=pipeline)

    data = [
        Bar(r.asset_id, at, *(D(p),) * 4, D(10**7), None, None, TimeFrame.D1)
        for at in _DAYS
        for r, p in zip((_LATER, STOCK), ("102", "42"), strict=True)
    ]
    inputs = _inputs((_LATER, STOCK), [("102", "42")], plan, configure=dated)
    return replace(inputs, dataset=inputs.dataset.of("FAMILY", data[:records]))


def test_what_is_received_later_is_not_sold_before_it_arrives() -> None:
    """Two trading days: a bond converted on Monday the 2nd gives shares on Wednesday."""

    sell = _buy(STOCK, "-250")
    plan = {1: [_buy(_LATER, "10")], 2: [_convert(_LATER, "10")], 3: [sell], 4: [sell]}
    run = through_every_driver(_over_days(plan))
    sold = [f.filled_at for f in run.pipeline.fills if f.asset_id == STOCK.asset_id]
    assert sold == [_DAYS[4]]  # refused on Tuesday, and asked for again on Wednesday
    # Of 250, a hundred cover what was short, and only the rest are waited for.
    hedged = {1: [_buy(_LATER, "10"), _buy(STOCK, "-100")], 2: [_convert(_LATER, "10")]}
    waiting = _over_days(hedged, records=6)
    (owed,) = waiting.uninterrupted().run.pipeline.portfolio.unsettled
    assert (owed.quantity, owed.settles_at) == (D(150), _DAYS[3] - 3600)
    assert _book(through_every_driver(_over_days(hedged))) == {"STOCK": ("150", "6120.00")}


def test_what_may_be_sold_leaves_out_what_has_not_arrived() -> None:
    """It holds a hundred, and has two hundred and fifty on their way (V45-F87).

    It was told it might sell all of them, and was refused. A target of none sells the hundred
    and, once the others are there, the rest; until v4.5 it sold nothing until then.
    """

    seen: list[tuple[str, str]] = []

    class Closes(_Says):
        def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
            asked = list(super().on_slice(context, event))
            told = context.portfolio.sellable(STOCK.asset_id)
            seen.append((f"{context.holdings.quantity(STOCK.asset_id).normalize():f}",
                         f"{told.normalize():f}"))  # fmt: skip
            if self._seen >= 3:
                asked.append(Intent("A", STOCK.asset_id, D(0), timestamp=event.timestamp,
                                    kind=IntentKind.TARGET_QUANTITY))  # fmt: skip
            return asked

    held: Mapping[int, Sequence[Intent]] = {
        1: [_buy(_LATER, "10"), _buy(STOCK, "100")], 2: [_convert(_LATER, "10")]
    }  # fmt: skip
    before = _over_days(held)

    def running() -> RuntimeState:
        return start_strategy(create_runtime(), "A", Closes("A", held), config={},
                              subscriptions=frozenset({"slices"}), at=1.0)  # fmt: skip

    run = replace(before, strategies=running).uninterrupted().run
    assert seen == [("0", "0"), ("100", "100"), ("350", "100"), ("250", "250"), ("0", "0")]
    sold = [(fill.quantity, fill.filled_at) for fill in run.pipeline.fills
            if fill.asset_id == STOCK.asset_id and fill.side.name == "SELL"]  # fmt: skip
    assert sold == [(D(100), _DAYS[3]), (D(250), _DAYS[4])]


def test_a_split_restates_the_terms_or_stops_the_run() -> None:
    split = ScheduledSplit(Split(STOCK.asset_id, D(2)), 150.0)
    plan = {1: [_buy(BOND, "10")], 3: [_convert(BOND, "10")]}
    prices = [("102", "42"), ("102", "42"), ("102", "21"), ("102", "21")]
    schedule = RunSchedule.of(splits=[split])
    with pytest.raises(RuntimeValidationError, match="converted by the units of before"):
        _inputs((BOND, STOCK), prices, plan, schedule=schedule).uninterrupted()
    wrong = replace(BOND, revisions=(TermsRevision(150.0, conversion=_into((STOCK, "49"))),))
    with pytest.raises(RuntimeValidationError, match="into 50"):
        _inputs((wrong, STOCK), prices, plan, schedule=schedule).uninterrupted()
    stated = replace(BOND, revisions=(TermsRevision(150.0, conversion=_into((STOCK, "50"))),))
    run = through_every_driver(_inputs((stated, STOCK), prices, plan, schedule=schedule))
    assert _book(run) == {"STOCK": ("500", "10200.00")}


# --------------------------------------------------------------------------- #
# What is refused, and what is written
# --------------------------------------------------------------------------- #


#: Something converted into a contract that pays its gains as they are made has no cost to give it.
PERPETUAL = InstrumentRecord(
    "PERP", AssetType.CRYPTO, "XSYN", "USD",
    economics=InstrumentEconomics(D(1), SettlementModel.PERPETUAL),
)  # fmt: skip
ODD = _share("ODD", conversion=_into((PERPETUAL, "1")))


@pytest.mark.parametrize(
    ("asked", "why"),
    [
        (_convert(FUND, "500"), "1000 units at a time"),
        (_convert(FUND, "3000"), "holds 2000"),
        (_convert(ONE, "1"), "declares no terms"),
        (_convert(FUND, "-1000"), "what is converted is held"),
        (_convert(BOND, "-1"), "is not made of what it is converted into"),
        (_convert(ODD, "1"), "paid as they are made"),
    ],
)
def test_what_the_terms_or_the_holding_do_not_allow_moves_nothing(asked: Intent, why: str) -> None:
    plan = {1: [_buy(FUND, "2000"), _buy(BOND, "1"), _buy(ODD, "1")], 3: [asked]}
    records = (FUND, ONE, TWO, BOND, STOCK, ODD, PERPETUAL)
    prices = [("20.80", "20", "40", "102", "42", "10", "10")] * 4
    run = through_every_driver(_inputs(records, prices, plan))
    (reason,) = _why(run)
    assert why in reason
    assert set(_book(run)) == {"ETF", "CB", "ODD"}
    assert _realized(run) == "0.00"


@pytest.mark.parametrize("model", [SettlementModel.PERPETUAL, SettlementModel.FUTURES_VARIATION])
def test_no_cost_is_carried_into_a_contract_that_has_none(model: SettlementModel) -> None:
    """A thousand of shares exchanged for one left the account a thousand poorer (V45-F45)."""

    contract = replace(PERPETUAL, economics=InstrumentEconomics(D(1), model))
    share = _share("OLD")
    into = HoldingExchange(share.asset_id, (ExchangeLeg(contract.asset_id, D(1), D(1)),))
    schedule = RunSchedule.of(exchanges=[ScheduledExchange(into, 150.0)])
    inputs = _inputs((share, contract), [("100", "110")] * 4, {1: [_buy(share, "10")]},
                     schedule=schedule)  # fmt: skip
    with pytest.raises(RuntimeValidationError, match="no cost to give another holding"):
        inputs.uninterrupted()


# --------------------------------------------------------------------------- #
# A right, which is paid for to be used (V45-F55)
# --------------------------------------------------------------------------- #

#: One share for twelve dollars.
RIGHT = replace(_share("RIGHT"), conversion=_into((STOCK, "1"), paid_per_unit=D(12)))
_RIGHTS: Sequence[Sequence[str]] = [["3.00", "15.00"]] * 2 + [["4.00", "16.00"]] * 3


def test_what_a_right_costs_to_use_is_part_of_what_the_share_cost() -> None:
    """A hundred at three dollars, used at twelve: shares at fifteen, and nothing lost."""

    plan = {1: [_buy(RIGHT, "100")], 3: [_convert(RIGHT, "100")]}
    run = through_every_driver(_inputs([RIGHT, STOCK], _RIGHTS, plan))
    assert _why(run) == [] and _book(run) == {"STOCK": ("100", "1500.00")}
    assert _realized(run) == "0.00"
    assert run.pipeline.portfolio.cash.balance("USD") == D(1_000_000) - 300 - 1200


def test_a_short_is_covered_at_what_the_right_and_its_use_cost() -> None:
    plan = {1: [_buy(RIGHT, "100"), _buy(STOCK, "-100")], 3: [_convert(RIGHT, "100")]}
    run = through_every_driver(_inputs([RIGHT, STOCK], _RIGHTS, plan))
    assert _book(run) == {}
    # Sold at fifteen, delivered at fifteen: the share has gone to sixteen, and it is nothing here.
    assert _realized(run) == "0.00"
    (*_, trade) = run.pipeline.trade_records
    assert trade.asset_id == STOCK.asset_id and trade.realized_pnl == 0


def test_a_right_the_account_cannot_pay_to_use_is_kept() -> None:
    dear = replace(RIGHT, conversion=_into((STOCK, "1"), paid_per_unit=D(12_000)))
    plan = {1: [_buy(dear, "100")], 3: [_convert(dear, "100")]}
    run = through_every_driver(_inputs([dear, STOCK], _RIGHTS, plan))
    (why,) = _why(run)
    assert "costs 1200000" in why and "the account has 999700" in why
    assert _book(run) == {"RIGHT": ("100", "300.00")}


def test_a_right_that_leaves_the_list_for_nothing_needs_no_terms_after_it() -> None:
    changes = [
        MembershipChange("LIST", RIGHT.asset_id, MembershipKind.ADDITION, 1.0, 1.0),
        MembershipChange("LIST", RIGHT.asset_id, MembershipKind.DELISTING, 200.0, 1.0, D(0), "USD"),
    ]

    def listed(config: RunConfig) -> RunConfig:
        registry = config.pipeline.instruments
        assert registry is not None
        held = register_universe(registry, HistoricalUniverse("LIST", tuple(changes)))
        return replace(config, pipeline=replace(config.pipeline, instruments=held))

    plan = {1: [_buy(RIGHT, "100")]}
    run = through_every_driver(_inputs([RIGHT, STOCK], _RIGHTS, plan, configure=listed))
    assert _book(run) == {} and _realized(run) == "-300.00"


def test_a_strategy_converts_its_own_and_not_anothers() -> None:
    mine, theirs = {1: [_buy(BOND, "4")], 3: [_convert(BOND, "5")]}, {1: [_buy(BOND, "6")]}
    run = through_every_driver(_inputs((BOND, STOCK), [("102", "42")] * 4, mine, second=theirs))
    (why,) = _why(run)
    assert "asked to convert 5" in why and "holds 4.0" in why and "account holds 10.0" in why
    own = through_every_driver(
        _inputs(
            (BOND, STOCK), [("102", "42")] * 4, {**mine, 3: [_convert(BOND, "4")]}, second=theirs
        )
    )
    assert _book(own) == {"CB": ("6", "6120.00"), "STOCK": ("100", "4080.00")}


def test_the_terms_are_written_only_where_they_are_stated() -> None:
    full = _into(
        (ONE, "0.6"), (TWO, "0.2"), cash_per_unit=D("1.5"), cash_currency="USD",
        fee_per_unit=D("0.01"), fee=D(5), multiple=D(100), opens=1.0, closes=9.0,
        settles=SettlementRule(SettlementBasis.TRADING_DAYS, 1), both_ways=True,
    )  # fmt: skip
    for terms in (full, RIGHT.conversion):
        written = json.loads(serialize(conversion_to_primitives(terms)))
        assert conversion_from_primitives(written) == terms
    record = replace(FUND, conversion=full)
    registry = registry_of(record, ONE, TWO)
    payload = json.loads(serialize(capture(registry)))
    assert payload["schema_version"] == 6
    assert restore(from_primitives(payload)).instruments == registry.instruments
    plain = json.loads(serialize(capture(registry_of(ONE))))
    assert "conversion" not in plain["instruments"][0] and plain["schema_version"] == 4


def test_what_is_no_conversion_is_refused() -> None:
    with pytest.raises(InstrumentInputError, match="into one ConversionComponent at least"):
        ConversionTerms(())
    with pytest.raises(InstrumentInputError, match="names each of its components once"):
        _into((ONE, "1"), (ONE, "2"))
    with pytest.raises(InstrumentInputError, match="more than nothing"):
        _into((ONE, "0"))
    with pytest.raises(InstrumentInputError, match="before it opens"):
        _into((ONE, "1"), opens=5.0, closes=4.0)
    with pytest.raises(InstrumentInputError, match="into other instruments"):
        replace(ONE, conversion=_into((ONE, "1")))
    for other in ({"cash_per_unit": D(1)}, {"both_ways": True}):
        with pytest.raises(InstrumentInputError, match="brings no cash with it"):
            _into((ONE, "1"), paid_per_unit=D(12), **other)
    # A conversion of nothing is no intent at all.
    failed = _inputs((BOND, STOCK), [("102", "42")] * 2, {1: [_convert(BOND, "0")]}).uninterrupted()
    (failure,) = failed.run.strategy_failures
    assert "how many units, and not zero" in failure.error
