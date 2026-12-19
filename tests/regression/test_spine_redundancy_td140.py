"""Work a record did twice, or rebuilt where nothing changed, done once (v4.3, WS-15, TD-140).

* The risk refresh names the trading day of the same limit at the same instant
  once: a step's resync after a fill asked what its first asked, and every
  record of one instant asks alike.
* ``price_refusal`` compares a payload's prices without building a generator,
  in the same order and stopping at the same one.
* ``AppendOnlyLog.extend`` builds one view rather than one an element, and the
  OMS appends a fused transition's two events as one extension.
* An order's refusal text is formatted only when a transition is refused.
* Validation, a contribution split and a cost's rounding read constants and a
  kept quantum rather than building them on every call.
* A record that asks nothing takes the strategies and the allocation's start in
  one state.
"""

from __future__ import annotations

import dataclasses
import decimal
from collections.abc import Iterator
from decimal import Decimal

import pytest

from alphalab.common.append_log import AppendOnlyLog
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.core.enums import OrderStatus, OrderType
from alphalab.execution.costs import CostContext
from alphalab.market.bar import Bar, TimeFrame
from alphalab.market.quote import Quote
from alphalab.market.tick import Tick
from alphalab.oms.exceptions import InvalidTransitionError, OrderValidationError
from alphalab.oms.ids import OrderId
from alphalab.oms.order import Order
from alphalab.oms.status import Side
from alphalab.oms.validation import validate_order
from alphalab.risk import engine as risk_engine
from alphalab.risk.limits import DailyLossLimit
from alphalab.risk.state import RiskState
from alphalab.runtime._pipeline import records
from alphalab.runtime._pipeline.economics import _economics_of
from alphalab.runtime._pipeline.instruments import _expired_at
from alphalab.runtime.execution_pipeline import ExecutionPipeline, ExecutionPipelineState
from tests.integration.harness import (
    ScriptedStrategy,
    permissive_risk_limits,
    pipeline_config,
    running_strategy_state,
)

ASSET = "00000000-0000-4000-8000-000000000140"
STRATEGY = "00000000-0000-4000-8000-000000000141"


# --- the trading day, named once an instant ----------------------------------------


def _limits_state(zone: str) -> RiskState:
    limits = dataclasses.replace(
        permissive_risk_limits(), daily_loss=DailyLossLimit(Decimal("1000"), zone)
    )
    return RiskState(active_limits=limits)


def test_the_same_limit_at_the_same_instant_names_the_day_it_named() -> None:
    state = _limits_state("UTC")
    nav = Decimal("1000000.00")
    first = risk_engine._day_after(state, nav, 1_700_000_000.0)
    again = risk_engine._day_after(state, nav, 1_700_000_000.0)
    later = risk_engine._day_after(state, nav, 1_700_090_000.0)
    assert first == again
    assert first[1] == "2023-11-14" and later[1] == "2023-11-15"


def test_another_limit_at_the_same_instant_names_its_own_day() -> None:
    """The kept answer is the one limit's: a desk in Tokyo is a day ahead of UTC here."""

    instant = 1_700_000_000.0  # 22:13 UTC on 2023-11-14, 07:13 on the 15th in Tokyo
    nav = Decimal("1000000.00")
    utc = risk_engine._day_after(_limits_state("UTC"), nav, instant)
    tokyo = risk_engine._day_after(_limits_state("Asia/Tokyo"), nav, instant)
    utc_again = risk_engine._day_after(_limits_state("UTC"), nav, instant)
    assert (utc[1], tokyo[1], utc_again[1]) == ("2023-11-14", "2023-11-15", "2023-11-14")


# --- price_refusal without a generator -----------------------------------------------


def _old_price_refusal(state: ExecutionPipelineState, payload: object) -> str | None:
    """``price_refusal`` as it was before TD-140, for comparison."""

    if isinstance(payload, Quote):
        asset_id = payload.asset_id
        mark = ACCOUNTING_CONTEXT.divide(
            ACCOUNTING_CONTEXT.add(payload.bid, payload.ask), Decimal("2")
        )
        shown: tuple[Decimal, ...] = (payload.bid, payload.ask)
    elif isinstance(payload, Bar):
        asset_id = payload.asset_id
        mark = payload.close
        shown = (payload.open, payload.high, payload.low, payload.close)
    elif isinstance(payload, Tick):
        asset_id, mark, shown = payload.asset_id, payload.price, (payload.price,)
    else:
        return None
    expired = _expired_at(state, asset_id)
    if expired is not None and payload.timestamp > expired:
        return f"{asset_id} expired"  # not reached: this registry declares no expiry
    if mark > 0 and all(price >= 0 for price in shown):
        return None
    economics = _economics_of(state, asset_id)
    if economics is not None and economics.allows_negative_prices:
        return None
    return (
        f"{asset_id} is priced at {mark} (showing {', '.join(str(p) for p in shown)}): its "
        "prices must be positive unless its declared economics allow negative prices "
        "(ACC-007), so the record is refused rather than marked or traded on."
    )


def _quote(bid: str, ask: str) -> Quote:
    return Quote(
        asset_id=ASSET,
        timestamp=2.0,
        bid=Decimal(bid),
        ask=Decimal(ask),
        bid_size=Decimal("1"),
        ask_size=Decimal("1"),
        venue="SIM",
        currency="USD",
    )


def _bar(open_: str, high: str, low: str, close: str) -> Bar:
    return Bar(
        ASSET,
        2.0,
        Decimal(open_),
        Decimal(high),
        Decimal(low),
        Decimal(close),
        Decimal("10"),
        None,
        None,
        TimeFrame.M1,
    )


def _tick(price: str) -> Tick:
    return Tick(ASSET, 2.0, Decimal(price), Decimal("1"), "T1", "SIM", "USD")


def _payloads() -> Iterator[object]:
    for bid, ask in [("1", "2"), ("0", "2"), ("-1", "2"), ("1", "-1"), ("-1", "1"), ("0", "0")]:
        yield _quote(bid, ask)
    for prices in [
        ("1", "2", "1", "2"),
        ("-1", "2", "1", "2"),
        ("1", "2", "-1", "2"),
        ("1", "2", "1", "0"),
        ("0", "0", "0", "0"),
    ]:
        yield _bar(*prices)
    for price in ("1", "0", "-1"):
        yield _tick(price)
    yield object()


def test_price_refusal_answers_as_it_did_for_every_kind_of_price() -> None:
    state = ExecutionPipeline.initialize(
        pipeline_config(STRATEGY),
        running_strategy_state(STRATEGY, ScriptedStrategy(STRATEGY, ASSET, {})),
        1.0,
    )
    for payload in _payloads():
        assert records.price_refusal(state, payload) == _old_price_refusal(state, payload)
    # A price no comparison can order raises as it did, from the same comparison.
    nan = _quote("NaN", "1")
    with decimal.localcontext(ACCOUNTING_CONTEXT):
        with pytest.raises(decimal.InvalidOperation):
            _old_price_refusal(state, nan)
        with pytest.raises(decimal.InvalidOperation):
            records.price_refusal(state, nan)


# --- extending a log in one view -----------------------------------------------------


def _stepwise(log: AppendOnlyLog[int], items: tuple[int, ...]) -> AppendOnlyLog[int]:
    for item in items:
        log = log.append(item)
    return log


@pytest.mark.parametrize("items", [(), (7,), (7, 8), (7, 8, 9)])
def test_a_log_extended_at_once_is_the_log_appended_in_turn(items: tuple[int, ...]) -> None:
    newest = AppendOnlyLog([1, 2, 3])
    assert list(newest.extend(items)) == list(_stepwise(AppendOnlyLog([1, 2, 3]), items))
    # From an older view: the newer entries past it are not its own.
    base = AppendOnlyLog([1, 2, 3])
    older = base.append(4)
    newer = older.append(5)
    extended = older.extend(items)
    assert list(extended) == [1, 2, 3, 4, *items]
    assert list(newer) == [1, 2, 3, 4, 5], "the newer view is untouched"
    assert list(base) == [1, 2, 3]
    if not items:
        assert newest.extend(items) is newest
    # A retained log keeps its count of what it dropped.
    trimmed = AppendOnlyLog(range(40)).retain_last(5)
    assert trimmed.extend(items).dropped == trimmed.dropped == 35
    assert list(trimmed.extend(items)) == [35, 36, 37, 38, 39, *items]


def test_a_log_extends_by_any_iterable_once() -> None:
    def generated() -> Iterator[int]:
        yield from (4, 5)

    assert list(AppendOnlyLog([1]).extend(generated())) == [1, 4, 5]


# --- an order's refusal text ---------------------------------------------------------


def _order(status: OrderStatus) -> Order:
    return Order(
        OrderId.generate(),
        STRATEGY,
        ASSET,
        Side.BUY,
        OrderType.MARKET,
        status,
        Decimal("10"),
        Decimal("0"),
        Decimal("10"),
        None,
        None,
        Decimal("0"),
        1.0,
        1.0,
        {},
    )


@pytest.mark.parametrize(
    ("transition", "expected"),
    [
        (lambda o: o.accept(2.0), "Cannot accept order in status: filled"),
        (lambda o: o.reject(2.0), "Cannot reject order in status: filled"),
        (lambda o: o.cancel(2.0), "Cannot cancel a closed order. Status: filled"),
        (lambda o: o.expire(2.0), "Cannot expire a closed order. Status: filled"),
        (
            lambda o: o.partial_fill(Decimal("1"), Decimal("1"), 2.0),
            "Cannot partially fill order in status: filled",
        ),
        (lambda o: o.fill(Decimal("1"), Decimal("1"), 2.0), "Cannot fill order in status: filled"),
        (lambda o: o.replace(Decimal("20"), 2.0), "Cannot replace closed order."),
    ],
)
def test_a_refused_transition_says_what_it_said(transition: object, expected: str) -> None:
    filled = _order(OrderStatus.FILLED)
    with pytest.raises(InvalidTransitionError) as refused:
        transition(filled)  # type: ignore[operator]
    assert str(refused.value) == expected


def test_a_stop_limit_without_its_stop_is_still_refused() -> None:
    order = _order(OrderStatus.NEW)
    stop_limit = Order(
        order.order_id,
        STRATEGY,
        ASSET,
        Side.BUY,
        OrderType.STOP_LIMIT,
        OrderStatus.NEW,
        Decimal("10"),
        Decimal("0"),
        Decimal("10"),
        Decimal("101"),
        None,
        Decimal("0"),
        1.0,
        1.0,
        {},
    )
    with pytest.raises(OrderValidationError, match="Stop orders require a valid stop price"):
        validate_order(stop_limit, 1.0)


# --- a cost's rounding by a kept quantum ---------------------------------------------


def test_each_currency_rounds_to_its_own_unit_whatever_was_rounded_before() -> None:
    def context(currency: str, units: int | None) -> CostContext:
        return CostContext(
            ASSET,
            Side.BUY,
            Decimal("10"),
            Decimal("101.2345"),
            currency,
            "SIM",
            1.0,
            minor_units=units,
        )

    amount = Decimal("1234.56789")
    for currency, units, expected in [
        ("USD", 2, Decimal("1234.57")),
        ("JPY", 0, Decimal("1235")),
        ("USD", 2, Decimal("1234.57")),
        ("KWD", 3, Decimal("1234.568")),
        ("BTC", 8, Decimal("1234.56789000")),
    ]:
        rounded = context(currency, units).money(amount)
        assert rounded == expected and rounded.as_tuple() == expected.as_tuple(), currency
