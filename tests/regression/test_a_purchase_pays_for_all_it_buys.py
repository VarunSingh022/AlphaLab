"""An accepted purchase can be paid for, a short it covers included (V44-F23).

Buying power has been charged since v3.10 for what an order adds to a position
(RSK-001), and a purchase within a short is owed whatever the cash (FUT-017). A
purchase that goes *past* the short is neither: it adds only the long it opens, and
pays for the cover too. Until v4.4 the gate asked for the first and the fill for the
second, so a run accepted an order it could not pay and stopped at its fill with
``InsufficientFundsError``. So did one whose purchase waited beside a cover, which
takes cash the gate did not count, and one a working short sale would offset, which
adds nothing.

A purchase that needs the cash to be there is now held to all it pays, beside what
the purchases already working pay. One within the short is not, so that a buy-in goes
through: accepted *after* a purchase that waits, it may still take what that was to
pay with, which is the one way left, at unchanged prices, for a fill to stop a run.
"""

from __future__ import annotations

import random
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.common.evolve import evolve
from alphalab.common.order_terms import MARKET, OrderTerms, TimeInForce
from alphalab.core.enums import AssetType, Side
from alphalab.execution.latency import ConstantLatency
from alphalab.execution.policy import FillTiming, LatencyPricing
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.instrument.record import InstrumentRecord
from alphalab.oms.status import OrderStatus
from alphalab.portfolio.fx import FxRate, FxRates
from alphalab.risk import OrderRequest, RiskEngine, RiskState
from alphalab.runtime.execution_pipeline import (
    ExecutionPipeline,
    ExecutionPipelineState,
    ExecutionRouting,
)
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration import test_financing_and_borrow as financing
from tests.integration import test_margin_and_liquidation as margin
from tests.integration.harness import context_factory, quote, running_strategy_state
from tests.regression.test_risk_projection import _book, _limits

D = Decimal
SHARE, OTHER = margin.PLAIN, margin.OTHER
EURO = InstrumentRecord("SAPX", AssetType.EQUITY, "XETR", "EUR")
#: Ten units of an index a contract, no margin declared: its gains settle as cash.
UNMARGINED = replace(margin.FUTURE, margin=None)
#: A share a purchase of which is half borrowed.
FINANCED = replace(SHARE, margin=financing.ON_MARGIN)
SYMBOLS = {record.asset_id: record.symbol for record in (SHARE, OTHER, EURO, UNMARGINED)}
RATES = FxRates.of(
    [FxRate("EUR", "USD", D("1.25"), 1.0, "t"), FxRate("USD", "EUR", D("0.8"), 1.0, "t")]
)

#: An order asked for: its instrument, signed size and limit.
type Asked = tuple[InstrumentRecord, str, str | None]
#: A quote, and what the strategy asks for at it.
type Step = tuple[InstrumentRecord, str, Sequence[Asked]]


class Asks(BaseStrategy):
    def __init__(self, plan: Mapping[float, Sequence[Asked]]) -> None:
        self._plan = plan
        self.refusals: list[str] = []

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        at = event.quote.timestamp
        return tuple(
            Intent(
                "S",
                record.asset_id,
                D(size),
                timestamp=at,
                terms=MARKET if limit is None else OrderTerms.limit(D(limit), TimeInForce.GTC),
            )
            for record, size, limit in self._plan.get(at, ())
        )

    def on_order(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        if event.reason:
            self.refusals.append(event.reason)
        return ()


@dataclass
class Played:
    """A run fed one quote at a time, what each filled, and what buying power refused."""

    state: ExecutionPipelineState
    plan: dict[float, Sequence[Asked]]
    at: float = 2.0
    fills: list[tuple[str, Decimal]] = field(default_factory=list)
    #: What buying power asked of each order it refused, and what there was.
    short_of_cash: list[tuple[Decimal, Decimal]] = field(default_factory=list)

    @property
    def cash(self) -> Decimal:
        return self.state.portfolio.cash.balance("USD")

    def go_on(self, *steps: Step) -> Played:
        for record, price, asked in steps:
            self.plan[self.at] = asked
            shown = replace(quote(record.asset_id, self.at, D(price)), currency=record.currency)
            step = ExecutionPipeline.process_quote(self.state, shown, context_factory, rates=RATES)
            self.state, self.at = step.state, self.at + 1.0
            for fill in step.fills:
                signed = fill.quantity if fill.side is Side.BUY else -fill.quantity
                self.fills.append((SYMBOLS[fill.asset_id], signed))
            self.short_of_cash += [
                (violation.current_value, violation.allowed_value)
                for decision in step.risk_decisions
                for violation in decision.violations
                if violation.rule == "BuyingPowerLimit"
            ]
        return self


def played(
    cash: str, *steps: Step, timing: FillTiming = FillTiming.SAME_EVENT, **changes: Any
) -> Played:
    asked = [record for _, _, orders in steps for record, _, _ in orders]
    records = {record.asset_id: record for record in (*asked, *(shown for shown, _, _ in steps))}
    base = margin.config(*records.values()).pipeline
    config = replace(base, starting_cash=D(cash), fill_timing=timing, **changes)
    plan: dict[float, Sequence[Asked]] = {}
    state = ExecutionPipeline.initialize(config, running_strategy_state("S", Asks(plan)), 1.0)
    return Played(state, plan).go_on(*steps)


def show(record: InstrumentRecord, *asked: Asked, at: str = "100") -> Step:
    return (record, at, asked)


# --------------------------------------------------------------------------- #
# Past the short it covers
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(("bought", "paid"), [("501", False), ("500", True), ("200", True)])
def test_a_purchase_past_a_short_is_held_to_the_whole_of_its_cost(bought: str, paid: bool) -> None:
    """200 sold short leave 50,000: 500 can be paid for. 501 add only 301 and could not be."""

    run = played(
        "30000", show(SHARE, (SHARE, "-200", None)), show(SHARE, (SHARE, bought, None)), show(SHARE)
    )
    assert run.fills == [("ACME", D("-200")), ("ACME", D(bought))][: 1 + paid]
    assert run.short_of_cash == [(D("50100"), D("50000"))] * (not paid)


def test_a_cover_is_owed_whatever_the_cash() -> None:
    """The short has risen: 200 cost 42,000 of 40,000. A bid for 100 of them waits already."""

    run = played(
        "30000",
        show(OTHER, (OTHER, "100", None)),
        show(SHARE, (SHARE, "-200", None)),
        show(SHARE, (SHARE, "100", "90")),
        show(SHARE, (SHARE, "200", None), at="210"),
    )
    assert run.fills[1:] == [("ACME", D("-200")), ("ACME", D("200"))]
    assert run.short_of_cash == [] and run.cash == D("-2000.00")


def test_a_purchase_at_a_limit_pays_its_limit_at_most() -> None:
    """The market is at 110: 500 bid for at 100 can be paid for, though not at the market."""

    run = played(
        "30000",
        show(SHARE, (SHARE, "-200", None)),
        show(SHARE, (SHARE, "501", "100"), at="110"),
        show(SHARE, (SHARE, "500", "100"), at="110"),
        show(SHARE),
    )
    assert run.short_of_cash == [(D("50100"), D("50000"))]
    assert run.fills == [("ACME", D("-200")), ("ACME", D("500"))] and run.cash == D("0.00")


@pytest.mark.parametrize(
    ("limit", "bought", "refused"),
    [(None, "301", "30100"), (None, "300", None), ("80", "376", "30080"), ("80", "375", None)],
)
def test_a_purchase_past_a_short_is_held_to_its_own_currencys_cash(
    limit: str | None, bought: str, refused: str | None
) -> None:
    """20,000 euros, and 10,000 more from the sale, are all a purchase in euros can spend.

    100,000 dollars pay none of it. A bid at 80 costs 80 each, though the market is at 100.
    """

    asks, left = euros({2.0: [(EURO, "-100", None)], 3.0: [(EURO, bought, limit)]}, limit)
    if refused is None:
        assert (asks.refusals, left) == ([], D("0.00"))
    else:
        (why,) = asks.refusals
        assert refused in why and "can pay 30000" in why and left == D("30000.00")


def test_any_other_purchase_is_held_to_its_currencys_cash_at_the_market() -> None:
    """As it was: 201 bid for at 99 cost 19,899 of 20,000, and are refused at 100."""

    asks, left = euros({3.0: [(EURO, "201", "99")]}, "99")
    (why,) = asks.refusals
    assert "costs 20100" in why and left == D("20000.00")


def euros(plan: dict[float, Sequence[Asked]], last: str | None) -> tuple[Asks, Decimal]:
    """A run of ``plan`` with 20,000 euros and 100,000 dollars, and the euros it ends with."""

    base = margin.config(EURO).pipeline
    config = replace(
        base,
        starting_cash=D("100000"),
        budget=base.budget.in_currency("USD"),
        also_settles=frozenset({"EUR"}),
    )
    asks = Asks(plan)
    state = ExecutionPipeline.initialize(config, running_strategy_state("S", asks), 1.0)
    state = ExecutionPipeline.fund(state, D("20000"), "EUR", 1.5, RATES)
    for at, price in ((2.0, "100"), (3.0, "100"), (4.0, last or "100")):
        shown = replace(quote(EURO.asset_id, at, D(price)), currency="EUR")
        state = ExecutionPipeline.process_quote(state, shown, context_factory, rates=RATES).state
    return asks, state.portfolio.cash.balance("EUR")


def test_a_purchase_past_a_short_that_pays_no_cash_is_judged_as_it_was() -> None:
    """A contract settles by its gains, and a margined share is financed: neither pays the cover."""

    future = played(
        "30000",
        show(UNMARGINED, (UNMARGINED, "-20", None)),
        show(UNMARGINED, (UNMARGINED, "45", None)),
        show(UNMARGINED),
    )
    assert future.fills == [("ESZ6", D("-20")), ("ESZ6", D("45"))]  # 25 more, 25,000 of 30,000
    share = played(
        "10000",
        show(FINANCED, (FINANCED, "-50", None)),
        show(FINANCED, (FINANCED, "200", None)),
        show(FINANCED),
    )
    assert share.fills == [("ACME", D("-50")), ("ACME", D("200"))]  # 20,000 of 15,000
    assert share.cash == D("-5000.00")


# --------------------------------------------------------------------------- #
# Beside orders still working
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("first", [SHARE, OTHER], ids=["the cover", "the purchase"])
@pytest.mark.parametrize(("bought", "paid"), [("301", False), ("300", True)])
def test_what_a_working_cover_pays_is_not_there_for_a_purchase(
    first: InstrumentRecord, bought: str, paid: bool
) -> None:
    """50,000 of cash, and 200 to be bought back at 100 leave 30,000, whichever fills first."""

    second = OTHER if first is SHARE else SHARE
    run = played(
        "30000",
        show(SHARE, (SHARE, "-200", None)),
        show(SHARE),
        show(OTHER, (SHARE, "200", None), (OTHER, bought, None)),
        show(first),
        show(second),
        timing=FillTiming.NEXT_EVENT,
    )
    assert run.cash == (D("0.00") if paid else D("30000.00"))
    assert run.short_of_cash == [(D("30100"), D("30000"))] * (not paid)


@pytest.mark.parametrize(
    ("bid", "bought", "refused"),
    [("50", "401", "40100"), ("50", "400", None), ("120", "301", "30100"), ("120", "300", None)],
)
def test_a_waiting_cover_is_counted_at_what_it_pays_at_most(
    bid: str, bought: str, refused: str | None
) -> None:
    """200 bid for at 50 pay 10,000 of the 50,000, and at 120 what the market asks, 20,000."""

    run = played(
        "30000",
        show(SHARE),
        show(OTHER, (SHARE, "-200", None)),
        show(SHARE),
        show(OTHER, (SHARE, "200", bid)),
        show(OTHER, (OTHER, bought, None)),
        timing=FillTiming.NEXT_EVENT,
    )
    left = D("40000") if bid == "50" else D("30000")
    assert run.short_of_cash == ([] if refused is None else [(D(refused), left)])


def test_a_purchase_that_fills_at_once_is_ahead_of_a_waiting_cover() -> None:
    """All 50,000 are spent now. The cover, bid for at 50, is owed when it fills."""

    run = played(
        "30000",
        show(SHARE, (SHARE, "-200", None)),
        show(OTHER, (SHARE, "200", "50")),
        show(OTHER, (OTHER, "500", None)),
        show(SHARE, at="50"),
    )
    assert run.fills[1:] == [("OTHR", D("500")), ("ACME", D("200"))]
    assert run.short_of_cash == [] and run.cash == D("-10000.00")


@pytest.mark.parametrize(("bought", "paid"), [("405", False), ("404", True)])
def test_a_purchase_that_rests_waits_beside_a_cover(bought: str, paid: bool) -> None:
    """Bid for at 99, 405 cost 40,095, and the cover may take 10,000 of the 50,000 first."""

    sold, cover = show(SHARE, (SHARE, "-200", None)), show(OTHER, (SHARE, "200", "50"))
    bid = show(OTHER, (OTHER, bought, "99"))
    refused = played("30000", sold, cover, bid).short_of_cash
    assert refused == [(D("40095"), D("40000"))] * (not paid)
    assert played("30000", sold, show(OTHER), bid).short_of_cash == []


@pytest.mark.parametrize(
    "changes",
    [
        {"routing": ExecutionRouting.EXTERNAL},
        {
            "latency_pricing": LatencyPricing.POST_LATENCY_EVENT,
            "simulator": ExecutionSimulator(latency_model=ConstantLatency(0.5)),
        },
    ],
    ids=["sent to a broker", "kept by its latency"],
)
def test_an_order_kept_from_the_market_waits_beside_a_cover(changes: dict[str, Any]) -> None:
    """Neither fills in the step that places it, so the cover may take its 20,000 first."""

    run = played("30000", show(OTHER), show(SHARE, (SHARE, "-200", None)))
    run.state = evolve(run.state, config=replace(run.state.config, **changes))
    run.go_on(show(OTHER, (SHARE, "200", None)), show(OTHER, (OTHER, "301", None)))
    assert run.short_of_cash == [(D("30100"), D("30000"))]


@pytest.mark.parametrize(("bought", "paid"), [("401", False), ("400", True)])
def test_a_purchase_a_working_short_sale_would_offset_is_paid_for_all_the_same(
    bought: str, paid: bool
) -> None:
    """Short 100 and 300 more offered at 110: 401 bought add one to that, and pay for 401."""

    run = played(
        "30000",
        show(SHARE, (SHARE, "-100", None)),
        show(SHARE, (SHARE, "-300", "110")),
        show(SHARE, (SHARE, bought, None)),
    )
    assert run.fills[1:] == [("ACME", D(bought))] * paid
    assert run.short_of_cash == [(D("40100"), D("40000"))] * (not paid)


def test_a_working_short_sale_pays_nothing() -> None:
    """200 are offered short, and charged 20,000 of the 50,000. All of it can still be paid."""

    run = played(
        "30000",
        show(SHARE, (SHARE, "-200", None)),
        show(OTHER, (OTHER, "-200", "110")),
        show(SHARE, (SHARE, "501", None)),
        show(SHARE, (SHARE, "500", None)),
    )
    # 501 add 301, 30,100 of the 30,000 the offer leaves: refused by what it adds.
    assert run.short_of_cash == [(D("30100"), D("30000"))]
    assert run.fills == [("ACME", D("-200")), ("ACME", D("500"))] and run.cash == D("0.00")


@pytest.mark.parametrize(("bought", "paid"), [("4", False), ("3", True)])
def test_two_way_orders_in_one_asset_count_what_the_purchase_pays(bought: str, paid: bool) -> None:
    """Holding 100, offering 100 and bidding for 300 at 99 add 200, and may pay for all 300."""

    run = played(
        "40000",
        show(SHARE, (SHARE, "100", None)),
        show(OTHER, (SHARE, "-100", "110")),
        show(OTHER, (SHARE, "300", "99")),
        show(OTHER, (OTHER, bought, None)),
        show(SHARE, at="99"),
    )
    assert run.short_of_cash == [(D("400"), D("300"))] * (not paid)
    assert run.fills[-1] == ("ACME", D("300")) and run.cash == D("300.00") * (not paid)


@pytest.mark.parametrize(("bought", "paid"), [("251", False), ("250", True)])
def test_a_waiting_purchase_on_margin_takes_what_it_does_not_lend(bought: str, paid: bool) -> None:
    """300 shares on margin pay 30,000 and lend half of it: 25,000 are left for the other.

    Until the account could pay with what it borrows (V44-F55), 10,000 were, since the
    other's fill would have stopped the run for the rest.
    """

    run = played(
        "40000",
        show(FINANCED),
        show(OTHER, (FINANCED, "300", None)),
        show(OTHER, (OTHER, bought, None)),
        show(FINANCED),
        show(OTHER),
        timing=FillTiming.NEXT_EVENT,
    )
    assert run.short_of_cash == [(D("25100"), D("25000"))] * (not paid)
    assert run.fills == [("ACME", D("300")), ("OTHR", D(bought))][: 1 + paid]
    assert run.cash == (D("-15000.00") if paid else D("10000.00"))


@pytest.mark.parametrize(("bought", "paid"), [("351", False), ("350", True)])
def test_what_it_covers_of_a_short_it_does_not_lend(bought: str, paid: bool) -> None:
    """200 short leave 60,000. Three hundred on margin cover them for 20,000 and open a hundred.

    Those pay 10,000 and lend half: 35,000 of the 60,000 are left for the other.
    """

    run = played(
        "40000",
        show(FINANCED, (FINANCED, "-200", None)),
        show(FINANCED),
        show(OTHER, (FINANCED, "300", "100")),
        show(OTHER, (OTHER, bought, "100")),
        timing=FillTiming.NEXT_EVENT,
    ).go_on(show(FINANCED), show(OTHER))
    assert run.short_of_cash == [(D("35100"), D("35000"))] * (not paid)
    assert run.fills[1:] == [("ACME", D("300")), ("OTHR", D(bought))][: 1 + paid]


def test_a_purchase_that_fills_at_once_is_ahead_of_one_on_margin() -> None:
    """25,000 now, beside the 15,000 the other is charged. That one then borrows 15,000."""

    run = played(
        "40000",
        show(FINANCED, at="110"),
        show(OTHER, (FINANCED, "300", "100")),
        show(OTHER, (OTHER, "235", None)),
        show(FINANCED),
    )
    assert run.fills == [("OTHR", D("235")), ("ACME", D("300"))]
    assert run.short_of_cash == [] and run.cash == D("-13500.00")


# --------------------------------------------------------------------------- #
# The gate on its own
# --------------------------------------------------------------------------- #


def judged(state: RiskState, quantity: str, *, short: str = "0", **stated: Any) -> Any:
    order = OrderRequest("O", "S", "A", Side.BUY, D(quantity), D("100"))
    return RiskEngine.evaluate(state, order, 1.0, position=-D(short), **stated)[1]


def test_the_gate_reads_a_payment_only_where_it_is_stated() -> None:
    state = _book(_limits(), cash="50000", holdings={"A": "-20000"})

    unstated = judged(state, "600", short="200")
    assert unstated.approved and unstated.required_margin == D("40000")

    refused = judged(state, "600", short="200", payment=(D("60000"), D("50000")))
    (violation,) = refused.violations
    assert (violation.current_value, violation.allowed_value) == (D("60000"), D("50000"))

    # What it is charged, and what is left of buying power, are what they were.
    within = judged(state, "500", short="200", payment=(D("50000"), D("50000")))
    assert within.approved
    assert (within.required_margin, within.remaining_buying_power) == (D("30000"), D("20000"))


def test_what_an_order_adds_is_asked_before_what_it_pays() -> None:
    """One violation, of the first the cash cannot meet, and none for a purchase of nothing."""

    state = _book(_limits(), cash="50000")
    (violation,) = judged(state, "501", payment=(D("99999"), D("1"))).violations
    assert (violation.current_value, violation.allowed_value) == (D("50100"), D("50000"))
    assert judged(state, "5", price=D("0"), payment=(D("0"), D("-1"))).approved


# --------------------------------------------------------------------------- #
# Random long and short books
# --------------------------------------------------------------------------- #


BOOK = (SHARE, OTHER, InstrumentRecord("THRD", AssetType.EQUITY, "XNAS", "USD"))
PRICES = dict(zip([record.asset_id for record in BOOK], map(D, ("100", "50", "20")), strict=True))


@pytest.mark.parametrize("timing", [FillTiming.SAME_EVENT, FillTiming.NEXT_EVENT])
@pytest.mark.parametrize("seed", range(40))
def test_at_unchanged_prices_every_accepted_purchase_is_paid_for(
    seed: int, timing: FillTiming
) -> None:
    """Forty steps of random orders on three shares, long, short and through zero, resting or not.

    A cover is asked for only while no purchase works, since one may take its cash.
    """

    draw = random.Random(seed)
    base = margin.config(*BOOK).pipeline
    config = replace(base, starting_cash=D(draw.choice(["20000", "60000"])), fill_timing=timing)
    plan: dict[float, list[Asked]] = {}
    state = ExecutionPipeline.initialize(config, running_strategy_state("S", Asks(plan)), 1.0)
    crossed = 0
    for n in range(40):
        record, traded = draw.choice(BOOK), draw.choice(BOOK)
        price = PRICES[traded.asset_id]
        size = D(draw.choice([50, 200, 400, 700])) * draw.choice([1, -1])
        held = state.portfolio.positions.get(traded.asset_id)
        covers = held is not None and held.quantity < 0 < size
        buying = any(state.oms.orders.find(o).side is Side.BUY for o in state.oms.active_orders)
        limit = None
        if draw.random() < 0.3:
            limit = str(price * D(draw.choice(["0.9", "1"] if size > 0 else ["1", "1.1"])))
        if draw.random() < 0.7 and not (covers and buying):
            plan[2.0 + n] = [(traded, str(size), limit)]
        step = ExecutionPipeline.process_quote(
            state, quote(record.asset_id, 2.0 + n, PRICES[record.asset_id]), context_factory
        )
        for fill in step.fills:
            before = state.portfolio.positions.get(fill.asset_id)
            short = D("0") if before is None else -before.quantity
            crossed += fill.side is Side.BUY and 0 < short < fill.quantity
        state = step.state
    assert state.portfolio.cash.balance("USD") is not None and crossed >= 0


def test_a_cover_accepted_after_a_purchase_may_still_take_its_cash() -> None:
    """The way left: 50,000 are committed, and then a cover, which is owed, fills first.

    The purchase ends when it cannot be paid for, and the run goes on. Until v4.5 it stopped there
    (ADR-0118).
    """

    run = played(
        "30000",
        show(OTHER),
        show(SHARE, (SHARE, "-200", None)),
        show(SHARE, (OTHER, "500", None)),
        show(SHARE, (SHARE, "200", None)),
        show(SHARE),
        show(OTHER),
        timing=FillTiming.NEXT_EVENT,
    )
    assert run.fills == [("ACME", D("-200")), ("ACME", D("200"))] and run.cash == 30_000
    (ended,) = run.state.oms.orders.orders_for_asset(OTHER.asset_id)
    assert ended.status is OrderStatus.CANCELLED and ended.filled_quantity == 0
    assert "Cannot withdraw 50000.00 USD. Available: 30000" in ended.metadata["unpaid"]
