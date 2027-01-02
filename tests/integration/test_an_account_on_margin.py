"""What an account on margin may buy, and pays with (v4.4, ADR-0097, V44-F55).

A purchase on margin spends its initial requirement of buying power and borrows the rest
against what it buys (FUT-018). The requirement was asked of the cash, and the first
purchase had spent all of its price from it: 180 shares at half down could be bought with
ten thousand in one order and not in four, a gain could not be borrowed on, and no short
could be added once the longs were on. A purchase resting on cash that a margined one then
spent stopped the run at its fill. v4.2.1 and v4.3.0 did the same.

What the holdings lend is their value less their haircut and what they require. It is what
an order on margin may commit, and what a fill may be paid with, once the cash is spent.
What a purchase *not* on margin may be placed with is cash, as it was.
"""

from __future__ import annotations

import random
import re
from collections.abc import Mapping, Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import RunSchedule
from alphalab.core.enums import AssetType
from alphalab.execution import FillTiming
from alphalab.instrument.margin import MarginBasis, MarginScenario, MarginTerms, ScenarioMargin
from alphalab.instrument.record import InstrumentRecord
from alphalab.market.quote import Quote
from alphalab.oms.status import OrderStatus, Side
from alphalab.portfolio.fx import NO_RATES, FxRate, FxRates
from alphalab.runtime._pipeline.margin import _lent_on_margin
from alphalab.runtime.execution_pipeline import (
    ExecutionPipeline,
    ExecutionPipelineState,
    margin_position,
)
from alphalab.runtime.run import RunConfig, RunState
from tests.integration.families import SID, family, through_every_driver
from tests.integration.harness import context_factory, equity, quote, running_strategy_state
from tests.integration.test_a_forced_trade_is_placed import (
    Asked,
    Plans,
    account,
    played,
    share,
    traded,
)
from tests.integration.test_fx_booking import CALENDARS, SPOT, WED
from tests.regression.test_a_purchase_pays_for_all_it_buys import Asks

D = Decimal
LEVERED = share()
PAID = equity("PAID")
#: A share that may be sold short on half its value, and is bought for cash.
SHORTED = share("SHRT", purchase_on_margin=False)

type Marks = Mapping[float, int]


def flat(*instants: float, at: int = 100) -> dict[float, int]:
    return dict.fromkeys(instants, at)


def refusals(run: RunState) -> list[str]:
    """Why each order that was not placed was not, as its strategy is told."""

    strategy = run.pipeline.strategy.strategies[SID].instance
    assert isinstance(strategy, Plans)
    return strategy.reasons


def short_of_margin(run: RunState) -> list[tuple[Decimal, Decimal]]:
    """The equity, and what would have been required of it, of each order it was too little for."""

    said = [re.search(r"equity ([\d.]+) against ([\d.]+) required", r) for r in refusals(run)]
    return [(D(each[1]), D(each[2])) for each in said if each is not None]


def short_of_cash(run: RunState) -> list[tuple[Decimal, Decimal]]:
    """What each order refused for buying power would have spent, and what there was."""

    return [
        (violation.current_value, violation.allowed_value)
        for decision in run.pipeline.risk.history
        for violation in decision.violations
        if violation.rule == "BuyingPowerLimit"
    ]


def _unpaid(pipeline: ExecutionPipelineState) -> list[str]:
    """Why each order the account could not pay for ended, in its order's own words (ADR-0118)."""

    whys = [order.metadata.get("unpaid", "") for order in pipeline.oms.orders.orders()]
    return [why.partition(" filled. ")[2] for why in whys if why]


def held(run: RunState, record: InstrumentRecord) -> int:
    return sum(units for _, units in traded(run, record))


def bought(sizes: Sequence[int], marks: Marks | None = None, **stated: Any) -> RunState:
    """``sizes`` of the levered share asked for, one a quote."""

    plan: dict[tuple[float, str], tuple[Asked, ...]] = {
        (2.0 + n, LEVERED.asset_id): ((units, ""),) for n, units in enumerate(sizes)
    }
    shown = marks or flat(*(2.0 + n for n in range(len(sizes) + 1)))
    return through_every_driver(played([LEVERED], {"LEVD": shown}, {SID: plan}, account(**stated)))


# --------------------------------------------------------------------------- #
# What it may buy
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("orders", [1, 2, 4, 5, 10, 20])
def test_the_most_that_can_be_bought_is_the_same_in_any_number_of_orders(orders: int) -> None:
    """Ten thousand at half down buys two hundred at a hundred, and no more however asked."""

    sizes = [200 // orders] * orders
    run = bought([*sizes, 1])
    assert held(run, LEVERED) == 200
    assert run.pipeline.portfolio.cash.balance("USD") == D(-10_000)
    assert short_of_margin(run) == [(D(10_000), D(10_050))] and short_of_cash(run) == []


@pytest.mark.parametrize(("more", "accepted"), [(72, True), (73, False)])
def test_what_a_holding_gains_may_be_borrowed_on(more: int, accepted: bool) -> None:
    """At 120 the equity is 13,600, which answers for 27,200 of stock: 226 shares, so 46 more.

    With 26 sold first, 72: a sale repays what was borrowed.
    """

    marks = {2.0: 100, 3.0: 120, 4.0: 120, 5.0: 120}
    run = bought([180, -26, more], marks)
    assert held(run, LEVERED) == 154 + more * accepted
    assert short_of_margin(run) == [(D(13_600), D(13_620))] * (not accepted)


def test_a_loss_is_lent_on_no_further() -> None:
    """At 90 the equity is 8,200 of 16,200: a hundred dollars over what the shares require."""

    run = bought([180, 2, 1], {2.0: 100, 3.0: 90, 4.0: 90, 5.0: 90})
    assert held(run, LEVERED) == 182
    # Two require 90 of it, and one more 45 of the ten that are left.
    assert short_of_margin(run) == [(D(8_200), D(8_235))]


@pytest.mark.parametrize(("units", "accepted"), [(20, True), (21, False)])
def test_a_short_may_be_added_once_the_longs_have_spent_the_cash(
    units: int, accepted: bool
) -> None:
    """160 on 10,000 lend 8,000 and 6,000 of it is owed. A short is charged its whole value."""

    plan = {(2.0, LEVERED.asset_id): ((160, ""),), (3.0, SHORTED.asset_id): ((-units, ""),)}
    marks = flat(2.0, 3.0, 4.0)
    run = through_every_driver(
        played([LEVERED, SHORTED], {"LEVD": marks, "SHRT": marks}, {SID: plan}, account())
    )
    assert traded(run, SHORTED) == [(3.0, -units)] * accepted
    assert short_of_cash(run) == [(D(2_100), D(2_000))] * (not accepted)


def test_a_purchase_its_terms_have_paid_from_cash_draws_on_nothing_lent() -> None:
    """Neither a share that declares no margin nor one whose terms allow none on a purchase."""

    plan = {
        (2.0, LEVERED.asset_id): ((100, ""),),
        (3.0, PAID.asset_id): ((1, ""),),
        (3.0, SHORTED.asset_id): ((1, ""),),
    }
    marks = flat(2.0, 3.0, 4.0)
    shown = {"LEVD": marks, "PAID": marks, "SHRT": marks}
    run = through_every_driver(played([LEVERED, PAID, SHORTED], shown, {SID: plan}, account()))
    assert held(run, LEVERED) == 100
    assert traded(run, PAID) == traded(run, SHORTED) == []
    assert short_of_cash(run) == [(D(100), D(0)), (D(100), D(0))]


def test_orders_waiting_count_against_what_is_lent() -> None:
    """150 require 7,500 of ten thousand, and thirty waiting at 90 as much as at a hundred."""

    plan = {
        (2.0, LEVERED.asset_id): ((150, ""),),
        (3.0, LEVERED.asset_id): ((30, "90"),),
        (4.0, LEVERED.asset_id): ((21, ""),),
        (5.0, LEVERED.asset_id): ((20, ""),),
    }
    run = through_every_driver(
        played([LEVERED], {"LEVD": flat(2.0, 3.0, 4.0, 5.0, 6.0)}, {SID: plan}, account())
    )
    assert held(run, LEVERED) == 170
    assert short_of_margin(run) == [(D(10_000), D(10_050))]


def test_what_waits_may_have_committed_the_cash_an_order_would_have_had() -> None:
    """A thousand is left of the cash. 900 of it answers for eighteen waiting, and ten need 500."""

    plan = {
        (2.0, LEVERED.asset_id): ((90, ""),),
        (3.0, LEVERED.asset_id): ((18, "90"),),
        (4.0, LEVERED.asset_id): ((10, ""),),
    }
    run = through_every_driver(
        played([LEVERED], {"LEVD": flat(2.0, 3.0, 4.0, 5.0)}, {SID: plan}, account())
    )
    assert held(run, LEVERED) == 100 and refusals(run) == []


def test_a_haircut_is_not_lent_on() -> None:
    """A tenth of each share's value is not collateral: 166 may be bought of ten thousand."""

    record = share(haircut=D("0.1"))
    plan = {(2.0 + n, record.asset_id): ((units, ""),) for n, units in enumerate((83, 83, 1))}
    run = through_every_driver(
        played([record], {"LEVD": flat(2.0, 3.0, 4.0, 5.0)}, {SID: plan}, account())
    )
    assert held(run, record) == 166
    # 1,670 of haircut would leave 8,330.
    assert short_of_margin(run) == [(D(8_330), D(8_350))]


# --------------------------------------------------------------------------- #
# What it pays with
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("first", ["paid", "levered"])
@pytest.mark.parametrize("model", [False, True], ids=["terms", "model"])
def test_a_waiting_purchase_and_one_on_margin_are_both_paid_for(first: str, model: bool) -> None:
    """Forty at 99 wait on 3,960 of cash. A hundred on margin take all of it, and lend 5,000."""

    paid: tuple[Asked, ...] = ((40, "99"),)
    levered: tuple[Asked, ...] = ((100, "100"),)
    asks = [(PAID, paid), (LEVERED, levered)]
    if first == "levered":
        asks.reverse()
    plan = {(2.0 + n, record.asset_id): orders for n, (record, orders) in enumerate(asks)}
    # Neither is met until the levered one is at 5.0, and the other at 6.0.
    marks = {
        "PAID": {2.0: 101, 3.0: 101, 4.0: 101, 5.0: 101, 6.0: 99, 7.0: 99},
        "LEVD": {2.0: 101, 3.0: 101, 4.0: 101, 5.0: 100, 6.0: 100, 7.0: 100},
    }
    moves = {LEVERED.asset_id: D("0.5")}
    declared = ScenarioMargin(
        (
            MarginScenario("up", moves),
            MarginScenario("down", {asset: -move for asset, move in moves.items()}),
        ),
        maintenance_ratio=D("0.6"),
        floor_rate=D("0.1"),
    )
    run = through_every_driver(
        played([PAID, LEVERED], marks, {SID: plan}, account(model=declared if model else None))
    )
    assert traded(run, LEVERED) == [(5.0, 100)] and traded(run, PAID) == [(6.0, 40)]
    assert run.pipeline.portfolio.cash.balance("USD") == D(-3_960)
    assert refusals(run) == [] == short_of_cash(run)


def test_the_cash_there_is_pays_with_what_is_lent() -> None:
    """58 at 99 cost 5,742. Eighty on margin leave 2,000 of the cash, and lend 4,000."""

    plan: dict[tuple[float, str], tuple[Asked, ...]] = {
        (2.0, PAID.asset_id): ((58, "99"),),
        (3.0, LEVERED.asset_id): ((80, ""),),
    }
    marks = {"PAID": {2.0: 101, 3.0: 101, 4.0: 99}, "LEVD": {2.0: 100, 3.0: 100}}
    run = through_every_driver(played([PAID, LEVERED], marks, {SID: plan}, account()))
    assert (held(run, LEVERED), held(run, PAID)) == (80, 58)
    assert run.pipeline.portfolio.cash.balance("USD") == D(10_000 - 8_000 - 5_742)


def test_a_fill_past_what_is_lent_is_not_made() -> None:
    """The levered share halves before the other is met, and lends 2,500 for a cost of 3,960."""

    plan: dict[tuple[float, str], tuple[Asked, ...]] = {
        (2.0, PAID.asset_id): ((40, "99"),),
        (3.0, LEVERED.asset_id): ((100, ""),),
    }
    marks = {
        "PAID": {2.0: 101, 3.0: 101, 4.0: 99},
        "LEVD": {2.0: 100, 3.0: 100, 3.5: 50},
    }
    inputs = played([PAID, LEVERED], marks, {SID: plan}, account())
    (why,) = _unpaid(inputs.uninterrupted().run.pipeline)
    assert why.startswith("Cannot withdraw 3960.00 USD. Available: 0")


# --------------------------------------------------------------------------- #
# In a currency of its own
# --------------------------------------------------------------------------- #

EURO = replace(share("LEVE"), currency="EUR", exchange="XETR")
EURO_PAID = InstrumentRecord("PAIE", AssetType.EQUITY, "XETR", "EUR")


def _in_euros(plan: Mapping[tuple[float, str], Sequence[Asked]], marks: Any) -> Any:
    """Ten thousand dollars, five thousand euros bought with them, at a euro to 1.25 dollars."""

    def stated(config: RunConfig) -> RunConfig:
        config = account(cash=20_000)(config)
        budget = replace(config.pipeline.budget, currency="USD")
        pipeline = replace(config.pipeline, also_settles=frozenset({"EUR"}), budget=budget)
        return replace(config, pipeline=pipeline)

    inputs = played([EURO_PAID, EURO], marks, {SID: plan}, stated)
    rates = FxRates.of(
        [FxRate("EUR", "USD", D("1.25"), 1.0, "t"), FxRate("USD", "EUR", D("0.8"), 1.0, "t")]
    )
    state = ExecutionPipeline.initialize(inputs.config.pipeline, inputs.strategies(), 1.0)
    state = ExecutionPipeline.fund(state, D(5_000), "EUR", 1.5, rates)
    for record in inputs.dataset.records:
        assert isinstance(record.payload, Quote)
        state = ExecutionPipeline.process_quote(
            state, record.payload, context_factory, rates=rates
        ).state
    return state


def test_a_purchase_waiting_in_a_currency_is_paid_with_what_is_lent_in_it() -> None:
    """Forty at 99 euros wait on 5,000 of them, and a hundred on margin at 100 take them all."""

    plan: dict[tuple[float, str], tuple[Asked, ...]] = {
        (2.0, EURO_PAID.asset_id): ((40, "99"),),
        (3.0, EURO.asset_id): ((100, ""),),
    }
    marks = {"PAIE": {2.0: 101, 3.0: 101, 4.0: 99}, "LEVE": {2.0: 100, 3.0: 100, 4.0: 100}}
    state = _in_euros(plan, marks)
    assert {o.status for o in state.oms.orders.orders()} == {OrderStatus.FILLED}
    assert state.portfolio.cash.balance("EUR") == D(5_000) - D(10_000) - D(3_960)


def test_what_is_lent_is_in_the_accounts_currency_and_the_fill_in_its_own() -> None:
    """72 at 100 euros lend 4,500 dollars. The 3,960 euros the other costs are 4,950 of them."""

    plan: dict[tuple[float, str], tuple[Asked, ...]] = {
        (2.0, EURO_PAID.asset_id): ((40, "99"),),
        (3.0, EURO.asset_id): ((72, ""),),
    }
    marks = {"PAIE": {2.0: 101, 3.0: 101, 4.0: 99}, "LEVE": {2.0: 100, 3.0: 100}}
    # Dollars idle beside them pay for nothing in euros (ADR-0035).
    (why,) = _unpaid(_in_euros(plan, marks))
    assert why.startswith("Cannot withdraw 3960.00 EUR")


def test_a_currency_deal_is_paid_with_what_is_lent() -> None:
    """Five thousand euros wait at 1.05, and 200 levered shares take the dollars meanwhile."""

    pair = replace(SPOT, exchange="XFXV")
    plan: dict[tuple[float, str], tuple[Asked, ...]] = {
        (WED, pair.asset_id): ((5_000, "1.05"),),
        (WED + 60, LEVERED.asset_id): ((180, ""),),
    }

    def stated(config: RunConfig) -> RunConfig:
        config = account(cash=20_000)(config)
        budget = replace(config.pipeline.budget, currency="USD")
        return replace(
            config,
            pipeline=replace(
                config.pipeline,
                also_settles=frozenset({"EUR"}),
                budget=budget,
                calendars=CALENDARS,
            ),
        )

    data = [
        quote(pair.asset_id, WED, D("1.10")),
        quote(LEVERED.asset_id, WED, D(100)),
        quote(LEVERED.asset_id, WED + 60, D(100)),
        quote(pair.asset_id, WED + 120, D("1.04")),
    ]
    rates = [FxRate("EUR", "USD", D("1.10"), WED - 1, "t")]
    run = (
        family(
            [pair, LEVERED],
            data,
            lambda: Plans(plan),
            subscriptions=("quotes", "orders"),
            timing=FillTiming.SAME_EVENT,
            configure=stated,
            schedule=RunSchedule.of(rates=rates),
        )
        .uninterrupted()
        .run
    )
    assert refusals(run) == [] and run.strategy_failures == ()
    cash = run.pipeline.portfolio.cash
    assert (cash.balance("EUR"), cash.balance("USD")) == (D(5_000), D(20_000 - 18_000 - 5_250))


@pytest.mark.parametrize(("units", "accepted"), [(25, True), (26, False)])
def test_a_purchase_beside_a_waiting_one_on_margin_leaves_it_what_it_does_not_lend(
    units: int, accepted: bool
) -> None:
    """Fifty on margin wait at 100 euros. They take 2,500 of the 5,000 there are."""

    plan: dict[tuple[float, str], tuple[Asked, ...]] = {
        (2.0, EURO.asset_id): ((50, "100"),),
        (3.0, EURO_PAID.asset_id): ((units, ""),),
    }
    marks = {"PAIE": {2.0: 100, 3.0: 100, 5.0: 100}, "LEVE": {2.0: 101, 3.0: 101, 4.0: 100}}
    state = _in_euros(plan, marks)
    orders = {o.asset_id: o.status for o in state.oms.orders.orders()}
    assert orders[EURO.asset_id] is OrderStatus.FILLED
    assert (EURO_PAID.asset_id in orders) is accepted
    spent = 5_000 + units * 100 * accepted
    assert state.portfolio.cash.balance("EUR") == D(5_000 - spent)


# --------------------------------------------------------------------------- #
# Kept, and over a whole book
# --------------------------------------------------------------------------- #


def _names(count: int) -> list[InstrumentRecord]:
    kinds: list[dict[str, Any]] = [
        {},
        {"haircut": D("0.15")},
        {"initial": D("0.8"), "maintenance": D("0.5")},
        {"purchase_on_margin": False},
        {"initial": D("40"), "maintenance": D("25"), "basis": MarginBasis.PER_CONTRACT},
    ]
    return [share(f"N{n:02d}", **kinds[n % len(kinds)]) for n in range(count)]


@pytest.mark.parametrize("count", [3, 12], ids=["read", "kept"])
@pytest.mark.parametrize("seed", range(6))
def test_what_is_lent_is_each_holdings_own_added_up(count: int, seed: int) -> None:
    """Read afresh for a few names, and kept as they change for many: the same figure."""

    draw = random.Random(seed)
    names = _names(count)
    plan: dict[tuple[float, str], tuple[Asked, ...]] = {}
    marks: dict[str, dict[float, int]] = {record.symbol: {} for record in names}
    price = {record.symbol: 100 for record in names}
    for step in range(60):
        record, at = draw.choice(names), 2.0 + step
        price[record.symbol] = max(20, price[record.symbol] + draw.randint(-6, 6))
        marks[record.symbol][at] = price[record.symbol]
        plan[at, record.asset_id] = ((draw.choice([-30, 20, 40, 80]), ""),)
    inputs = played(names, marks, {SID: plan}, account(cash=20_000))
    state = ExecutionPipeline.initialize(inputs.config.pipeline, inputs.strategies(), 1.0)
    terms = {record.asset_id: record.margin for record in names}
    compared = 0
    for record_ in inputs.dataset.records:
        assert isinstance(record_.payload, Quote)
        state = ExecutionPipeline.process_quote(state, record_.payload, context_factory).state
        lent = D(0)
        for asset_id, position in state.portfolio.positions.items():
            stated = terms[asset_id]
            assert isinstance(stated, MarginTerms)
            if position.quantity <= 0 or not stated.purchase_on_margin:
                continue
            value = position.quantity * position.market_price
            each = (
                position.quantity * stated.initial
                if stated.basis is MarginBasis.PER_CONTRACT
                else value * stated.initial
            )
            lent += max(D(0), value - each - value * stated.haircut)
        cash = state.portfolio.cash.balance("USD")
        there = _lent_on_margin(state, NO_RATES, record_.timestamp)
        assert there == max(D(0), lent + min(D(0), cash))
        standing = margin_position(state, NO_RATES, record_.timestamp)
        assert (D(0) if standing is None else standing.lent) == lent
        if standing is not None:
            assert standing.excess == max(D(0), standing.equity - standing.initial)
        compared += bool(lent) and cash < 0
    assert compared


BOOK = (LEVERED, PAID, SHORTED)


def test_no_accepted_order_stops_a_run_or_leaves_the_account_short_of_its_margin() -> None:
    """Sixty books of sixty orders at unchanged prices: long, short, waiting, on margin or not.

    A cover is asked for only while no purchase waits, since one may take its cash.
    """

    borrowed = beside = 0
    shown_once = {record.symbol: flat(2.0) for record in BOOK}
    stated = played(BOOK, shown_once, {SID: {}}, account()).config.pipeline
    for seed in range(60):
        draw = random.Random(seed)
        plan: dict[float, Sequence[tuple[InstrumentRecord, str, str | None]]] = {}
        # An order waits for its asset's next quote, among those of three.
        config = replace(stated, fill_timing=draw.choice(list(FillTiming)[:2]))
        state = ExecutionPipeline.initialize(config, running_strategy_state("S", Asks(plan)), 1.0)
        for n in range(60):
            record, at = draw.choice(BOOK), 2.0 + n
            units = draw.choice([5, 20, 45, 90]) * draw.choice([1, 1, -1])
            position = state.portfolio.positions.get(record.asset_id)
            covers = position is not None and position.quantity < 0 < units
            orders = [state.oms.orders.find(order) for order in state.oms.active_orders]
            waiting = any(order.side is Side.BUY for order in orders)
            if not (covers and waiting):
                wait = draw.choice([None, None, "100", "90" if units > 0 else "110"])
                plan[at] = [(record, str(units), wait)]
            before = state.portfolio.cash.balance("USD")
            # The share not on margin is quoted least, so that its orders wait the longest.
            (shown,) = draw.choices(BOOK, weights=(6, 1, 3))
            step = ExecutionPipeline.process_quote(
                state, quote(shown.asset_id, at, D(100)), context_factory
            )
            state = step.state
            cash, book = state.portfolio.cash.balance("USD"), state.portfolio.positions
            assert cash + sum(p.quantity * 100 for p in book.values()) == D(10_000), seed
            standing = margin_position(state, NO_RATES, at)
            assert standing is None or standing.equity >= standing.initial, seed
            borrowed += cash < 0
            # Paid for with what is lent: a share not on margin, for more than the cash.
            beside += any(
                fill.asset_id == PAID.asset_id
                and fill.side.value == "buy"
                and fill.quantity * 100 > max(D(0), before)
                for fill in step.fills
            )
    assert borrowed > 100 and beside >= 3, (borrowed, beside)
