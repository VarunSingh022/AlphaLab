"""Nobody sells at a locked limit up, and a short sale is not offered at the bid (ADR-0105).

A price limit that locks leaves the side that wants past it with nobody to trade with: that is
what a limit up is, on the exchanges that have one. A short-sale price test says where a short
may be offered: above the best bid under Regulation SHO's Rule 201 (17 CFR 242.201), at the best
ask or above it on the Hong Kong exchange (its "tick rule").
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import replace
from decimal import Decimal
from types import MappingProxyType
from typing import Any

import pytest

from alphalab.allocation.budget import CapitalBudget
from alphalab.backtesting import BacktestEngine
from alphalab.backtesting.algorithmic import AlgorithmAssignment, ExecutionPlan
from alphalab.common.order_terms import OrderTerms, TimeInForce
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType, OrderStatus
from alphalab.execution.algorithms import TWAP, Urgency
from alphalab.execution.policy import FillTiming
from alphalab.instrument.controls import (
    BandAction,
    BandReference,
    DeliveredControl,
    KnownControls,
    PriceBand,
    ReferenceBand,
    ShortSalePrice,
    ShortSaleTest,
    TradingControls,
    controls_from_primitives,
    controls_to_primitives,
    delivered_controls_from_primitives,
    delivered_controls_to_primitives,
)
from alphalab.instrument.exceptions import InstrumentInputError
from alphalab.instrument.margin import MarginBasis, MarginTerms
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.snapshot import capture, from_primitives, restore
from alphalab.market.bar import Bar, TimeFrame
from alphalab.market.quote import Quote
from alphalab.persistence import serialize
from alphalab.risk.limits import MarginLimit
from alphalab.runtime.execution_pipeline import ExecutionRouting
from alphalab.runtime.run import RunState
from alphalab.strategy.context import ShortSaleViewProtocol
from alphalab.strategy.events import Intent, IntentKind, Leg
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import SID, family, through_every_driver
from tests.integration.harness import permissive_risk_limits, registry_of

D = Decimal
SHARE = InstrumentRecord(
    "SYN", AssetType.EQUITY, "XSYN", "USD",
    economics=InstrumentEconomics(D(1), SettlementModel.CASH_EQUITY),
)  # fmt: skip
OTHER = InstrumentRecord(
    "OTH", AssetType.EQUITY, "XSYN", "USD",
    economics=InstrumentEconomics(D(1), SettlementModel.CASH_EQUITY),
)  # fmt: skip
ASSET = SHARE.asset_id
MINUTE = TimeFrame.parse("1m")

type Ask = Callable[[float], Iterable[Intent]]


class _Asks(BaseStrategy):
    """Asks at the ``n``-th thing its instrument shows, and keeps what it was told."""

    def __init__(self, plan: Mapping[int, Ask]) -> None:
        self._plan, self._seen = plan, 0
        self.rules: list[str] = []
        self.refused: list[str] = []

    def _next(self, context: Any, asset_id: str, at: float) -> Iterable[Intent]:
        if asset_id != ASSET:
            return ()
        self._seen += 1
        assert isinstance(context.universe, ShortSaleViewProtocol)
        rule = context.universe.short_sale_price(ASSET)
        self.rules.append("" if rule is None else rule.name)
        ask = self._plan.get(self._seen)
        return () if ask is None else tuple(ask(at))

    def on_bar(self, context: Any, event: Any) -> Iterable[Intent]:
        return self._next(context, event.bar.asset_id, event.timestamp)

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        return self._next(context, event.quote.asset_id, event.timestamp)

    def on_order(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.reason:
            self.refused.append(event.reason)
        return ()

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return [self._seen, self.rules, self.refused]

    def restore_state(self, payload: Any, version: int) -> None:
        self._seen, self.rules, self.refused = payload[0], list(payload[1]), list(payload[2])


MARKET = OrderTerms()


def _order(quantity: str, terms: OrderTerms = MARKET) -> Ask:
    return lambda at: (Intent(SID, ASSET, D(quantity), terms=terms, timestamp=at),)


def _bar(at: float, ohlc: str, asset_id: str = ASSET) -> Bar:
    first, high, low, last = (D(p) for p in ohlc.split())
    return Bar(asset_id, at, first, high, low, last, D(1_000_000), None, None, MINUTE)


def _bars(*shown: str) -> list[Bar]:
    return [_bar(60.0 * n, ohlc) for n, ohlc in enumerate(shown, 1)]


def _quotes(*shown: str) -> list[Quote]:
    made = []
    for n, sides in enumerate(shown, 1):
        bid, ask = (D(p) for p in sides.split())
        made.append(Quote(ASSET, 60.0 * n, bid, ask, D(1000), D(1000), "XSYN", "USD"))
    return made


def _run(
    data: Sequence[Any],
    plan: Mapping[int, Ask],
    controls: TradingControls,
    *,
    timing: FillTiming = FillTiming.NEXT_EVENT,
    records: Sequence[InstrumentRecord] = (SHARE,),
    changes: Mapping[str, Any] = MappingProxyType({}),
    **drivers: Any,
) -> RunState:
    registry = replace(registry_of(*records), controls=controls)
    inputs = family(
        records, data, lambda: _Asks(plan), subscriptions=("bars", "quotes", "orders"),
        timing=timing, **drivers,
        configure=lambda config: replace(
            config, pipeline=replace(config.pipeline, instruments=registry, **changes)
        ),
    )  # fmt: skip
    run = BacktestEngine.run(
        inputs.config, inputs.dataset, inputs.strategies(), inputs.contexts,
        schedule=inputs.schedule, execution=inputs.execution,
    ).run  # fmt: skip
    # The drivers are compared by what a run did: one that trades nothing shows them nothing.
    return through_every_driver(inputs) if run.pipeline.fills else run


def _fills(run: RunState) -> list[tuple[str, str, float]]:
    return [
        (fill.side.name, f"{fill.price.normalize():f}", fill.filled_at / 60.0)
        for fill in run.pipeline.fills
    ]


def _told(run: RunState) -> list[str]:
    asked = run.pipeline.strategy.strategies[SID].instance
    assert isinstance(asked, _Asks)
    return asked.refused


def _band(lower: str, upper: str, *, locks: bool = True) -> TradingControls:
    return TradingControls(
        (PriceBand(ASSET, 1.0, None, D(lower), D(upper), BandAction.REFUSE, locks),)
    )


# --------------------------------------------------------------------------- #
# V45-F11: a limit that locks
# --------------------------------------------------------------------------- #

LOCKED_THEN_OPEN = _bars(
    "10 10 10 10", "11 11 11 11", "11 11 11 11", "11 11 10.8 10.9", "10.9 11 10.7 11"
)


def test_a_purchase_waits_at_a_locked_limit_up_until_someone_sells() -> None:
    """Two bars locked at 11, the third trading down to 10.80: bought there, and not before."""

    run = _run(LOCKED_THEN_OPEN, {1: _order("100")}, _band("9", "11"))
    assert _fills(run) == [("BUY", "10.9", 4.0)]
    before = _run(LOCKED_THEN_OPEN, {1: _order("100")}, _band("9", "11", locks=False))
    assert _fills(before) == [("BUY", "11", 2.0)]


def test_a_sale_is_made_at_the_limit_up_and_a_purchase_at_the_limit_down() -> None:
    held = {1: _order("100"), 3: _order("-100")}
    up = _bars("10 10 10 10", "10 10 10 10", "10 10 10 10", "11 11 11 11")
    assert _fills(_run(up, held, _band("9", "11")))[1:] == [("SELL", "11", 4.0)]
    down = _bars("10 10 10 10", "10 10 10 10", "9 9 9 9", "9 9 9 9", "9 9.2 9 9.1")
    assert _fills(_run(down, held, _band("9", "11")))[1:] == [("SELL", "9.1", 5.0)]
    buys = _bars("10 10 10 10", "9 9 9 9")
    assert _fills(_run(buys, {1: _order("100")}, _band("9", "11"))) == [("BUY", "9", 2.0)]


@pytest.mark.parametrize(
    ("terms", "shown", "fills"),
    [
        # A limit at the limit up is in the queue there: met when the market trades inside it.
        (OrderTerms.limit(D(11)), "11 11 11 11", []),
        (OrderTerms.limit(D(11)), "11 11 10.9 11", [("BUY", "11", 2.0)]),
        (OrderTerms.limit(D(11)), "10.6 11 10.5 11", [("BUY", "10.6", 2.0)]),
        # One that must trade at once goes, and does not wait for the next bar.
        (OrderTerms(time_in_force=TimeInForce.IOC), "11 11 11 11", []),
        (OrderTerms(time_in_force=TimeInForce.IOC), "11 11 10.9 10.95", [("BUY", "10.95", 2.0)]),
        # A stop reached on the way up trades where it was reached; one gapped over waits.
        (OrderTerms.stop(D("10.5")), "10.2 11 10.2 11", [("BUY", "10.5", 2.0)]),
        (OrderTerms.stop(D("10.5")), "11 11 11 11", []),
    ],
)  # fmt: skip
def test_what_each_order_gets_of_one_bar(
    terms: OrderTerms, shown: str, fills: list[tuple[str, str, float]]
) -> None:
    data = _bars("10 10 10 10", shown)
    assert _fills(_run(data, {1: _order("100", terms)}, _band("9", "11"))) == fills


def test_a_stop_gapped_over_is_a_market_order_from_then_on() -> None:
    """It was reached: when the limit opens it buys, though the price is below its stop again."""

    data = _bars("10 10 10 10", "11 11 11 11", "10.4 10.4 10.3 10.4")
    run = _run(data, {1: _order("100", OrderTerms.stop(D("10.5")))}, _band("9", "11"))
    assert _fills(run) == [("BUY", "10.4", 3.0)]


def test_an_order_placed_as_the_bar_closes_meets_its_close_alone() -> None:
    """The bar traded inside the limit before the order was there, and closed locked."""

    data = _bars("10 10 10 10", "10.5 11 10.5 11", "11 11 11 11")
    run = _run(data, {2: _order("100")}, _band("9", "11"), timing=FillTiming.SAME_EVENT)
    assert _fills(run) == []


def test_a_quote_showing_someone_at_the_limit_is_no_lock() -> None:
    data = _quotes("10 10.01", "10.99 11", "11 11")
    assert _fills(_run(data, {1: _order("100")}, _band("9", "11"))) == [("BUY", "10.995", 2.0)]
    locked = _quotes("10 10.01", "11 11")
    assert _fills(_run(locked, {1: _order("100")}, _band("9", "11"))) == []


def test_a_band_rule_locks_at_the_limit_it_gives() -> None:
    rule = ReferenceBand(
        ASSET, 1.0, None, BandAction.REFUSE, lower_rate=D("0.1"), upper_rate=D("0.1"), locks=True
    )
    controls = TradingControls(
        references=(BandReference(ASSET, 1.0, D(10), "SYN"),), reference_bands=(rule,)
    )
    run = _run(LOCKED_THEN_OPEN, {1: _order("100")}, controls)
    assert _fills(run) == [("BUY", "10.9", 4.0)]


def test_a_package_waits_for_the_leg_that_is_locked() -> None:
    package: Ask = lambda at: (  # noqa: E731
        Intent(
            SID, "PAIR", D(100), timestamp=at, kind=IntentKind.PACKAGE,
            legs=(Leg(OTHER.asset_id, D(1)), Leg(ASSET, D(1))),
        ),
    )  # fmt: skip
    data = sorted(
        [*LOCKED_THEN_OPEN, *(_bar(60.0 * n, "5 5 5 5", OTHER.asset_id) for n in range(1, 6))],
        key=lambda bar: (bar.timestamp, bar.asset_id != OTHER.asset_id),
    )
    run = _run(data, {1: package}, _band("9", "11"), records=(SHARE, OTHER))
    assert sorted(_fills(run)) == [("BUY", "10.9", 4.0), ("BUY", "5", 4.0)]


def test_a_plans_children_find_nobody_at_a_locked_limit() -> None:
    """Four market children of a hundred, a minute apart, the second and third at a locked limit.

    Each is withdrawn there, and what they did not trade the plan puts to its later ones.
    """

    plan = ExecutionPlan(AlgorithmAssignment(TWAP(4, Urgency.neutral()), 240.0, D(1)))
    data = _bars("10 10 10 10", "10 10 10 10", "11 11 11 11", "11 11 11 11", *["10 10 10 10"] * 4)
    routed = {"routing": ExecutionRouting.ALGORITHMIC}
    run = _run(
        data, {1: _order("400")}, _band("9", "11"), timing=FillTiming.SAME_EVENT, changes=routed,
        execution=plan,
    )  # fmt: skip
    assert run.pipeline.fills
    assert all(price == "10" for _, price, _ in _fills(run))
    free = _run(
        data, {1: _order("400")}, _band("9", "11", locks=False), timing=FillTiming.SAME_EVENT,
        changes=routed, execution=plan,
    )  # fmt: skip
    assert "11" in {price for _, price, _ in _fills(free)}


def test_a_margin_call_cannot_sell_at_a_locked_limit_down() -> None:
    """600 of cash and 400 borrowed hold a hundred shares, which fall by the limit and lock.

    The call is made at 7 and its sale waits: nobody buys at 7 while the limit is locked. It
    is made at 6.40, when the market trades above that day's limit down, and not at 7.
    """

    terms = MarginTerms(MarginBasis.VALUE_RATE, D("0.5"), D("0.45"), purchase_on_margin=True)
    record = replace(SHARE, margin=terms)
    bands = tuple(
        PriceBand(record.asset_id, start, end, D(low), D(high), BandAction.REFUSE, True)
        for start, end, low, high in (
            (1.0, 150.0, "9", "11"), (150.0, 270.0, "7", "9"), (270.0, None, "6", "8"),
        )
    )  # fmt: skip
    data = _bars(
        "10 10 10 10", "10 10 10 10", "7 7 7 7", "7 7 7 7", "6.4 6.6 6.4 6.4", "6.4 6.6 6.4 6.4"
    )
    limits = permissive_risk_limits(D(10**6))
    account = {
        "starting_cash": D(600), "risk_limits": replace(limits, margin=MarginLimit(D(10))),
        "budget": CapitalBudget(D(2000), D(2000), strategy_budgets={SID: D(2000)}),
    }  # fmt: skip
    plan = {1: _order("100")}
    run = _run(data, plan, TradingControls(bands), records=(record,), changes=account)
    assert [(side, price) for side, price, _ in _fills(run)][:2] == [("BUY", "10"), ("SELL", "6.4")]
    unlocked = TradingControls(tuple(replace(band, locks=False) for band in bands))
    before = _run(data, plan, unlocked, records=(record,), changes=account)
    assert [(side, price) for side, price, _ in _fills(before)][:2] == [
        ("BUY", "10"),
        ("SELL", "7"),
    ]


def test_an_order_that_must_trade_at_once_goes_where_it_was_reached_beyond_the_band() -> None:
    """The bar opens past the band and closes inside it: its one turn is at that open."""

    data = _bars("10 10 10 10", "12 12 10 10.5", "10 10 10 10")
    now = OrderTerms(time_in_force=TimeInForce.IOC)
    run = _run(
        data, {1: _order("100", now)}, _band("9", "11", locks=False), timing=FillTiming.NEXT_OPEN
    )
    assert _fills(run) == []
    (order,) = run.pipeline.oms.orders.orders()
    assert order.status is OrderStatus.CANCELLED


# --------------------------------------------------------------------------- #
# V45-F26: where a short sale may be offered
# --------------------------------------------------------------------------- #


def _test(price: ShortSalePrice, start: float = 1.0, end: float | None = None) -> TradingControls:
    return TradingControls(short_sale_tests=(ShortSaleTest(ASSET, start, end, price),))


BID, ASK = ShortSalePrice.ABOVE_BID, ShortSalePrice.AT_ASK


@pytest.mark.parametrize(
    ("price", "limit", "admitted"),
    [
        (BID, "9.99", False), (BID, "10.00", False), (BID, "10.01", True), (BID, "10.02", True),
        (ASK, "10.00", False), (ASK, "10.01", False), (ASK, "10.02", True), (ASK, "10.03", True),
    ],
)  # fmt: skip
def test_a_short_is_offered_where_the_rule_lets_it_be(
    price: ShortSalePrice, limit: str, admitted: bool
) -> None:
    """Quoted 10.00 to 10.02: above the bid in the one, at the ask or above it in the other."""

    data = _quotes("10.00 10.02", "10.00 10.02", "10.40 10.42")
    run = _run(data, {1: _order("-100", OrderTerms.limit(D(limit)))}, _test(price))
    if admitted:
        assert _fills(run) == [("SELL", f"{D(limit).normalize():f}", 3.0)]
        assert _told(run) == []
    else:
        assert _fills(run) == []
        (reason,) = [r for r in _told(run) if "sold short" in r]
        assert (
            "above the best bid, 10.00" if price is BID else "than the best ask, 10.02"
        ) in reason


def test_a_market_order_that_would_be_short_is_refused_and_a_sale_of_what_is_held_is_not() -> None:
    data = _bars(*["10 10 10 10"] * 5)
    run = _run(data, {1: _order("-100")}, _test(BID))
    assert _fills(run) == [] and "a market order" in _told(run)[0]
    held = _run(data, {1: _order("100"), 3: _order("-100")}, _test(BID))
    assert [side for side, *_ in _fills(held)] == ["BUY", "SELL"]
    past = _run(data, {1: _order("100"), 3: _order("-150")}, _test(BID))
    assert [side for side, *_ in _fills(past)] == ["BUY"]


def test_where_nothing_is_quoted_the_last_price_stands_for_both_sides() -> None:
    data = _bars("10 10 10 10", "10 10.3 10 10.2")
    for price, limit, admitted in ((BID, "10", False), (BID, "10.1", True), (ASK, "10", True)):
        run = _run(data, {1: _order("-100", OrderTerms.limit(D(limit)))}, _test(price))
        assert bool(run.pipeline.fills) is admitted, (price, limit)


def test_a_short_already_working_waits_while_the_rule_is_in_force() -> None:
    """Placed at the second quote, the rule from the third to the fifth: it trades at the sixth."""

    data = _quotes(*["10.00 10.02"] * 7)
    rule = _test(BID, start=150.0, end=330.0)
    run = _run(data, {2: _order("-100")}, rule)
    assert _fills(run) == [("SELL", "10.01", 6.0)]
    at_once = _run(data, {2: _order("-100", OrderTerms(time_in_force=TimeInForce.IOC))}, rule)
    assert _fills(at_once) == []
    (order,) = at_once.pipeline.oms.orders.orders()
    assert order.status is OrderStatus.CANCELLED


def test_a_limit_the_market_rose_past_takes_nothing_until_it_is_the_better_offer() -> None:
    """Offered at 10.01 over a bid of 10.00, and the bid is 10.05 by the time it is there.

    To trade it would have to take the bid, which is the thing the rule forbids. At the fourth
    quote the market is below it again: it rests there, and is reached at the fifth.
    """

    data = _quotes("10.00 10.02", "10.05 10.07", "10.05 10.07", "9.98 9.99", "10.02 10.04")
    terms = OrderTerms.limit(D("10.01"))
    run = _run(data, {1: _order("-100", terms)}, _test(BID))
    # Priced to rest where it was placed, it rests, and is met by the market that rose to it.
    assert _fills(run) == [("SELL", "10.01", 2.0)]
    rule = _test(BID, start=90.0)
    taking = _run(data, {1: _order("-100", OrderTerms.limit(D("9.99")))}, rule)
    assert [(side, at) for side, _, at in _fills(taking)] == [("SELL", 5.0)]


def test_a_package_with_a_short_leg_is_refused_under_the_rule() -> None:
    package: Ask = lambda at: (  # noqa: E731
        Intent(
            SID, "PAIR", D(100), timestamp=at, kind=IntentKind.PACKAGE,
            legs=(Leg(OTHER.asset_id, D(1)), Leg(ASSET, D(-1))),
        ),
    )  # fmt: skip
    data = sorted(
        [
            bar
            for n in range(1, 5)
            for bar in (_bar(60.0 * n, "5 5 5 5", OTHER.asset_id), _bar(60.0 * n, "10 10 10 10"))
        ],
        key=lambda bar: (bar.timestamp, bar.asset_id != OTHER.asset_id),
    )
    refused = _run(data, {1: package}, _test(BID), records=(SHARE, OTHER))
    assert _fills(refused) == []
    assert (
        len(_run(data, {1: package}, TradingControls(), records=(SHARE, OTHER)).pipeline.fills) == 2
    )


def test_a_strategy_reads_the_rule_in_force() -> None:
    inputs = family(
        [SHARE], _quotes(*["10.00 10.02"] * 4), lambda: _Asks({}), subscriptions=("quotes",),
        configure=lambda config: replace(
            config,
            pipeline=replace(
                config.pipeline,
                instruments=replace(registry_of(SHARE), controls=_test(ASK, 100.0, 200.0)),
            ),
        ),
    )  # fmt: skip
    run = BacktestEngine.run(
        inputs.config, inputs.dataset, inputs.strategies(), inputs.contexts
    ).run
    asked = run.pipeline.strategy.strategies[SID].instance
    assert isinstance(asked, _Asks)
    assert asked.rules == ["", "AT_ASK", "AT_ASK", ""]


# --------------------------------------------------------------------------- #
# Written down
# --------------------------------------------------------------------------- #


def test_both_are_written_only_where_they_are_stated() -> None:
    locking = replace(_band("9", "11"), short_sale_tests=_test(ASK, 5.0, 9.0).short_sale_tests)
    written = json.loads(serialize(controls_to_primitives(locking)))
    assert written["bands"][0]["locks"] is True
    assert written["short_sale_tests"] == [
        {"asset_id": ASSET, "start": 5.0, "end": 9.0, "price": "AT_ASK"}
    ]
    assert controls_from_primitives(written) == locking
    plain = json.loads(serialize(controls_to_primitives(_band("9", "11", locks=False))))
    assert "locks" not in plain["bands"][0] and "short_sale_tests" not in plain

    for controls, version in ((locking, 6), (_band("9", "11", locks=False), 4)):
        registry = replace(registry_of(SHARE), controls=controls)
        payload = json.loads(serialize(capture(registry)))
        assert payload["schema_version"] == version
        assert restore(from_primitives(payload)).controls == controls


def test_a_delivered_one_reads_back_as_it_was_told() -> None:
    told = (
        DeliveredControl(_band("9", "11").bands[0], 2.0, "SYN", "n1", "1"),
        DeliveredControl(_test(BID).short_sale_tests[0], 3.0, "SYN", "n2", "1"),
    )
    written = json.loads(serialize(delivered_controls_to_primitives(told)))
    assert delivered_controls_from_primitives(written) == told
    known = KnownControls(None, told)
    assert known.short_sale_test(ASSET, 2.5) is None  # not yet heard
    assert known.short_sale_test(ASSET, 3.0) == told[1].control
    band = known.band(ASSET, 3.0)
    assert band is not None and band.locks


def test_what_is_no_rule_is_refused() -> None:
    with pytest.raises(InstrumentInputError, match="locks is True or False"):
        PriceBand(ASSET, 1.0, None, D(9), D(11), BandAction.REFUSE, 1)  # type: ignore[arg-type]
    with pytest.raises(InstrumentInputError, match="ends after it starts"):
        ShortSaleTest(ASSET, 5.0, 5.0, BID)
    with pytest.raises(InstrumentInputError, match="is a ShortSalePrice"):
        ShortSaleTest(ASSET, 5.0, None, "ABOVE_BID")  # type: ignore[arg-type]
    twice = (ShortSaleTest(ASSET, 1.0, 9.0, BID), ShortSaleTest(ASSET, 5.0, None, ASK))
    with pytest.raises(InstrumentInputError, match="Two short-sale tests"):
        TradingControls(short_sale_tests=twice)
