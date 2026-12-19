"""S-14 end to end: a book across markets constructed in dollars, its currency hedged (v4.3).

Example 88's book (``examples/_hedged_book.py``) holds two equities in each of
New York, London and Tokyo, a US Treasury note and a December index future
through a synthetic 2025. Every month it is constructed at minimum variance, in
dollars, and its currency is hedged as ADR-0077 has it:

* **Certified, in dollars.** Eight rebalances, at the first slice of each
  month from April -- once the model holds twelve weekly returns -- each
  ``OPTIMAL``. Each is solved again and
  its weights held to every constraint without the solver: 0.95 invested, a
  quarter at most in an asset, half in dollars, three tenths each in sterling
  and in yen.
* **Each foreign price converted at the slice's spot, by the pair's
  quotation**: sterling's rate as quoted, the yen's as its reciprocal.
* **The returns in each asset's own currency**: at every rebalance the
  covariance is each foreign asset's local weekly returns, by hand.
* **Reconciled.** At every rebalance the account holds the strategy's last
  targets, so no purchase was refused unseen. ADR-0077's settled point 8 was
  found here: a hedge cut back held back dollars its own sales pay.
* **The hedge is deals.** No position in a pair; every leg pending to 17
  December; what each line owes is its deals' sales, within it; every deal the
  rule asked for before the year's last forward quote filled at the next one.
* **The hedge changes only the currencies held.** Hedged and unhedged, the
  construction fills alike, fill for fill, and each currency's cash differs by
  exactly the hedge's legs.
* **Within tolerance.** At the end, each currency's net holding, counting the
  deal asked for at the last forward quote, is within its tolerance; by hand,
  sterling's is what that check left and the London shares' last move.
"""

from __future__ import annotations

import importlib.util
import math
import sys
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import ROUND_HALF_EVEN, Decimal
from itertools import pairwise
from pathlib import Path
from types import ModuleType
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from alphalab.backtesting import BacktestResult
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.core.enums import Side
from alphalab.lifecycle import digest_run
from alphalab.portfolio.types import TransactionType
from alphalab.portfolio_optimizer import ConstructionStatus, construct

ROOT = Path(__file__).resolve().parents[2]
DEFINITION = ROOT / "examples" / "_hedged_book.py"
NEW_YORK = ZoneInfo("America/New_York")
#: The solver's feasibility tolerance, as the book states it.
TOLERANCE = 1e-9


@pytest.fixture(scope="module")
def book() -> ModuleType:
    """The book's module, loaded under the name the example imports it by."""

    name = "_hedged_book"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, DEFINITION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def hedged(book: ModuleType) -> tuple[BacktestResult, Any]:
    return book.run(hedged=True)  # type: ignore[no-any-return]


@pytest.fixture(scope="module")
def unhedged(book: ModuleType) -> tuple[BacktestResult, Any]:
    return book.run(hedged=False)  # type: ignore[no-any-return]


def _multiplier(record: Any) -> Decimal:
    """A unit's multiplier: one for a share, which declares no economics."""

    return Decimal(1) if record.economics is None else record.economics.multiplier


def _last_at(prices: Mapping[float, Decimal], at: float) -> Decimal:
    return prices[max(instant for instant in prices if instant <= at)]


def _spot(book: ModuleType, pair: Any, at: float) -> Decimal:
    index = max(i for i, instant in enumerate(book.FX_INSTANTS) if instant <= at)
    return book.SPOTS[pair.asset_id][index]  # type: ignore[no-any-return]


# --------------------------------------------------------------------------- #
# Certified, in dollars
# --------------------------------------------------------------------------- #


def test_it_is_constructed_at_the_first_slice_of_each_month_from_april_certified(
    book: ModuleType, hedged: tuple[BacktestResult, Any]
) -> None:
    _, run = hedged
    records = run.rebalancer.records
    assert [datetime.fromtimestamp(r.instant, NEW_YORK).month for r in records] == list(
        range(4, 12)
    )
    instants = sorted({quote.timestamp for quote in book.dataset().records})
    for record in records:
        month = datetime.fromtimestamp(record.instant, NEW_YORK).date().replace(day=1)
        first = min(at for at in instants if datetime.fromtimestamp(at, NEW_YORK).date() >= month)
        assert record.instant == first
    # Each is Tokyo's close but November's, the FX quote: the pack closes Tokyo on the 3rd.
    hours = [datetime.fromtimestamp(r.instant, UTC).strftime("%H:%M") for r in records]
    assert hours == ["06:30"] * 7 + ["15:00"]
    assert all(r.status is ConstructionStatus.OPTIMAL for r in records)
    assert len(run.model.seen) == len(records) == 8


@pytest.mark.parametrize("number", [1, 4, 8], ids=["april", "july", "november"])
def test_what_was_certified_holds_every_constraint_evaluated_directly(
    book: ModuleType, hedged: tuple[BacktestResult, Any], number: int
) -> None:
    _, run = hedged
    view, problem, _ = run.model.seen[number - 1]
    record = run.rebalancer.records[number - 1]
    assert record.problem_id == problem.problem_id
    result = construct(problem)
    assert result.status is ConstructionStatus.OPTIMAL and result.weights is not None
    assert result.result_id == record.result_id
    weights = result.weights
    model = run.model
    assert math.fsum(weights.values()) == pytest.approx(model.invested, abs=TOLERANCE)
    assert all(-TOLERANCE <= w <= model.weight_cap + TOLERANCE for w in weights.values())
    shares: dict[str, float] = {}
    for asset, weight in weights.items():
        currency = book.BY_ID[asset].record.currency
        shares[currency] = shares.get(currency, 0.0) + weight
    assert shares["USD"] <= model.dollar_cap + TOLERANCE
    assert shares["GBP"] <= model.currency_cap + TOLERANCE
    assert shares["JPY"] <= model.currency_cap + TOLERANCE
    # Each target is its weight in whole units, in dollars: within one unit of it.
    for asset in problem.universe:
        multiplier = _multiplier(book.BY_ID[asset].record)
        unit = view.prices[asset] * multiplier / view.capital
        held = record.targets[asset] * view.prices[asset] * multiplier / view.capital
        assert abs(float(held) - weights[asset]) <= float(unit) + TOLERANCE


# --------------------------------------------------------------------------- #
# Converted at the slice's spot; returns in each asset's own currency
# --------------------------------------------------------------------------- #


def test_each_foreign_price_is_converted_at_the_slices_spot_by_the_pairs_quotation(
    book: ModuleType, hedged: tuple[BacktestResult, Any]
) -> None:
    _, run = hedged
    for view, _, _ in run.model.seen:
        cable = _spot(book, book.GBPUSD, view.instant)
        yen = ACCOUNTING_CONTEXT.divide(Decimal(1), _spot(book, book.USDJPY, view.instant))
        assert dict(view.rates) == {"GBP": cable, "JPY": yen}
        for asset in view.assets:
            record = book.BY_ID[asset].record
            local = _last_at(book.PRICES[asset], view.instant)
            rate = {"USD": Decimal(1), "GBP": cable, "JPY": yen}[record.currency]
            converted = local if rate == 1 else ACCOUNTING_CONTEXT.multiply(local, rate)
            assert view.prices[asset] == converted


def test_the_covariance_is_each_assets_weekly_returns_in_its_own_currency(
    book: ModuleType, hedged: tuple[BacktestResult, Any]
) -> None:
    # By hand at every rebalance: each foreign asset's last close of each ISO
    # week to the instant, in its own currency; its last twelve weekly returns;
    # their sample variance. The model states exactly that, the currency's move
    # hedged away.
    _, run = hedged
    foreign = [a for a, x in book.BY_ID.items() if x.record.currency != "USD"]
    assert len(foreign) == 4
    for view, problem, _ in run.model.seen:
        covariance = problem.covariance
        for asset in foreign:
            weekly: dict[tuple[int, int], Decimal] = {}
            for at, price in sorted(book.PRICES[asset].items()):
                if at <= view.instant:
                    year, week, _ = datetime.fromtimestamp(at, UTC).isocalendar()
                    weekly[(year, week)] = price
            closes = [weekly[w] for w in sorted(weekly)]
            local = [float(b / a - 1) for a, b in pairwise(closes)][-12:]
            mean = math.fsum(local) / 12
            variance = math.fsum((r - mean) * (r - mean) for r in local) / 11
            index = covariance.assets.index(asset)
            assert covariance.values[index][index] == variance


# --------------------------------------------------------------------------- #
# Reconciled
# --------------------------------------------------------------------------- #


def test_at_every_rebalance_the_account_holds_the_strategys_last_targets(
    hedged: tuple[BacktestResult, Any],
) -> None:
    result, run = hedged
    book: dict[str, Decimal] = {}
    for record, (view, _, account) in zip(run.rebalancer.records, run.model.seen, strict=True):
        assert dict(view.quantities) == book == account
        book = {asset: quantity for asset, quantity in record.targets.items() if quantity}
    held = {a: p.quantity for a, p in result.state.portfolio.positions.items() if p.quantity}
    assert held == book
    assert result.strategy_failures == ()
    assert all(decision.approved for decision in result.state.risk.history)


# --------------------------------------------------------------------------- #
# The hedge is deals
# --------------------------------------------------------------------------- #


def test_each_hedge_is_two_currencies_pending_to_the_value_date_on_its_line(
    book: ModuleType, hedged: tuple[BacktestResult, Any]
) -> None:
    result, _ = hedged
    portfolio = result.state.portfolio
    assert all(asset in book.BY_ID for asset in portfolio.positions)  # no position in a pair
    legs = [t for t in portfolio.ledger.transactions if t.type is TransactionType.FX_LEG]
    forwards = [f for f in result.state.fills if f.asset_id in book.HEDGES]
    assert len(legs) == 2 * len(forwards)
    pending = [e for e in portfolio.unsettled if e.asset_id in book.HEDGES]
    assert len(pending) == len(legs)
    assert {e.settles_at for e in pending} == {book.VALUE_INSTANT}
    for forward in (book.GBPUSD_FORWARD, book.USDJPY_FORWARD):
        line = forward.terms.line
        owed = -sum(
            (
                e.cash
                for e in pending
                if e.asset_id == forward.asset_id and e.currency == line.currency and e.cash < 0
            ),
            Decimal(0),
        )
        # By hand: what the pair's sales of the line's currency sum to.
        sold = Decimal(0)
        for fill in forwards:
            if fill.asset_id != forward.asset_id:
                continue
            if line.currency == "GBP" and fill.side is Side.SELL:
                sold += fill.quantity
            if line.currency == "JPY" and fill.side is Side.BUY:
                # Each leg rounded once to the yen, half-even (AC-18).
                sold += (fill.quantity * fill.price).quantize(Decimal(1), rounding=ROUND_HALF_EVEN)
        assert owed == sold and 0 < owed <= line.amount


def test_every_deal_asked_for_before_the_last_forward_quote_filled_at_the_next(
    book: ModuleType, hedged: tuple[BacktestResult, Any]
) -> None:
    result, run = hedged
    hedger = run.hedger
    for asset in book.HEDGES:
        asked = [c for c in hedger.deals if c.asset_id == asset]
        filled = [f for f in result.state.fills if f.asset_id == asset]
        quotes = list(book.FX_INSTANTS)
        last = quotes[-1]
        expected = [
            (
                quotes[quotes.index(c.at) + 1],
                abs(c.quantity),
                Side.BUY if c.quantity > 0 else Side.SELL,
            )
            for c in asked
            if c.at < last
        ]
        assert [(f.filled_at, f.quantity, f.side) for f in filled] == expected
    # The one deal asked for at the last forward quote is still working: no quote follows it.
    (working,) = result.state.oms.active_orders
    order = result.state.oms.orders.find(working)
    (final,) = [c for c in hedger.deals if c.at == book.FX_INSTANTS[-1]]
    assert order.asset_id == final.asset_id and order.remaining_quantity == abs(final.quantity)


# --------------------------------------------------------------------------- #
# The hedge changes only the currencies held
# --------------------------------------------------------------------------- #


def test_hedged_or_not_the_construction_fills_alike_and_each_currency_differs_by_the_legs(
    book: ModuleType,
    hedged: tuple[BacktestResult, Any],
    unhedged: tuple[BacktestResult, Any],
) -> None:
    (h, _), (u, _) = hedged, unhedged

    def construction(result: BacktestResult) -> list[tuple[Any, ...]]:
        return [
            (f.asset_id, f.side, f.quantity, f.price, f.filled_at)
            for f in result.state.fills
            if f.asset_id in book.BY_ID
        ]

    assert construction(h) == construction(u)
    legs = [t for t in h.state.portfolio.ledger.transactions if t.type is TransactionType.FX_LEG]
    for currency in ("USD", "GBP", "JPY"):
        moved = sum((t.quantity for t in legs if t.currency == currency), Decimal(0))
        cash = h.state.portfolio.cash.balance(currency) - u.state.portfolio.cash.balance(currency)
        assert cash == moved


# --------------------------------------------------------------------------- #
# Within tolerance
# --------------------------------------------------------------------------- #


def _net(book: ModuleType, result: BacktestResult, currency: str) -> Decimal:
    state = result.state
    total: Decimal = state.portfolio.cash.balance(currency)
    for asset, position in state.portfolio.positions.items():
        record = book.BY_ID[asset].record
        if record.currency == currency:
            total += position.quantity * state.market_prices[asset] * _multiplier(record)
    return total


def test_at_the_end_each_currency_is_within_its_tolerance_counting_the_last_deal(
    book: ModuleType, hedged: tuple[BacktestResult, Any]
) -> None:
    result, run = hedged
    hedger = run.hedger
    gbp = [c for c in hedger.checks if c.asset_id == book.GBPUSD_FORWARD.asset_id][-1]
    jpy = [c for c in hedger.checks if c.asset_id == book.USDJPY_FORWARD.asset_id][-1]
    assert gbp.at == jpy.at == book.FX_INSTANTS[-1]
    # Sterling: by hand, what the last check read, and London's last close after it.
    moved = Decimal(0)
    for asset, position in result.state.portfolio.positions.items():
        if book.BY_ID[asset].record.currency == "GBP":
            prices = book.PRICES[asset]
            moved += position.quantity * (prices[max(prices)] - _last_at(prices, gbp.at))
    held = _net(book, result, "GBP")
    assert held == gbp.exposure + moved
    assert abs(held + gbp.quantity) <= book.TOLERANCE["GBP"]
    # Yen: Tokyo closed before the last check, which dealt nothing.
    assert jpy.quantity == 0 and _net(book, result, "JPY") == jpy.exposure
    assert abs(jpy.exposure) <= book.TOLERANCE["JPY"]


def test_the_run_repeats_to_the_same_digest(
    book: ModuleType, hedged: tuple[BacktestResult, Any]
) -> None:
    again, _ = book.run(hedged=True)
    assert digest_run(again).result_id == digest_run(hedged[0]).result_id
