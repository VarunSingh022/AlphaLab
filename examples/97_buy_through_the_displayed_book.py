"""
AlphaLab Examples
=================

Example 97 : Buy Through the Displayed Book

Difficulty : Intermediate

Estimated Time : 10 minutes

Prerequisites
-------------

✓ Example 94 (depth replayed into a run's book)

Topics
------

• A fill policy that takes one displayed price after another, an execution at
  each (``BookWalkFill``, ADR-0086)
• The same order under the policies that fill at one price, with and without an
  impact model
• An order worked in slices, which finds what the slices before it left
• A limit order that takes what is within its limit and rests with the remainder

What this shows
---------------

A buyer wants 9,000 shares of a stock that shows 500 to 2,700 at each price. How
much does the size cost? Four answers from one feed:

* **filled at one price**, however large: the size costs nothing;
* **capped at the best price's size**: most of the order is never bought;
* **charged by an impact model**: what its coefficient says. The example works
  out the coefficient the book itself implies for five order sizes, and it is a
  different one for each;
* **walked**: what the displayed prices say, and no model.

Then the same 9,000 bought in six slices a few seconds apart, and with a limit
two cents above the best price. Everything the walk reports is worked out again
from the feed, and the example stops if the two differ.

The feed is **synthetic**, drawn from a fixed seed. A replayed book never met the
order: it cannot say how the market would have answered it. The run remembers
what it took and does not take it twice, which is as far as the data goes.

Run

    python examples/97_buy_through_the_displayed_book.py
"""

from __future__ import annotations

import random
import textwrap
from collections.abc import Iterable, Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Any

from alphalab.backtesting import (
    AlgorithmAssignment,
    BacktestEngine,
    BacktestResult,
    ExecutionPlan,
    MarketDataset,
)
from alphalab.common.order_terms import MARKET, OrderTerms
from alphalab.core.enums import AssetType
from alphalab.execution import BookWalkFill, ExecutionSimulator, FillPolicy
from alphalab.execution.algorithms import TWAP, Urgency
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.costs import (
    FREE,
    ExecutionCostModel,
    QuotedHalfSpread,
    SquareRootImpact,
)
from alphalab.execution.policy import FillTiming, ImmediateFill, StrictLiquidityCappedFill
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.lab import cash_account_limits, run_config
from alphalab.market import DepthSnapshot, OrderBookLevel
from alphalab.runtime import execution_assumptions
from alphalab.strategy import BaseStrategy, Intent, context_factory
from alphalab.strategy.context import DiscardingLogger, FixedClock
from alphalab.strategy.runtime import create_runtime, start_strategy

ACME = InstrumentRecord("ACME", AssetType.EQUITY, "XSYN", "USD")
REGISTRY = register_instruments(InstrumentRegistry(), (ACME,))
STRATEGY = "BUYER"
CASH = Decimal("5000000.00")
T0 = 1_700_000_000.0
TICK = Decimal("0.01")
#: The seconds of the feed, and the one the order is placed at.
SECONDS, PLACED = 60, 5
SIZE = Decimal(9000)
FREE_OF_COMMISSION = PerShareCommission(Decimal(0))


def feed(seed: int = 97) -> tuple[DepthSnapshot, ...]:
    """A book of ten prices a side each second, whose sizes come and go and whose middle drifts."""

    draw = random.Random(seed)
    middle = 5000
    sizes: dict[int, int] = {}
    books: list[DepthSnapshot] = []
    for second in range(SECONDS):
        middle += draw.choice((0, 0, 0, 0, 0, 0, -1, 1))
        prices = [*range(middle - 10, middle), *range(middle + 1, middle + 11)]
        for price in prices:
            if price not in sizes:
                sizes[price] = draw.randint(8, 22) * 100
            elif draw.random() < 0.3:
                sizes[price] = max(500, sizes[price] + draw.randint(-10, 10) * 100)
        sizes = {price: sizes[price] for price in prices}
        shown = {price: OrderBookLevel(TICK * price, Decimal(sizes[price]), 1) for price in prices}
        books.append(
            DepthSnapshot(
                ACME.asset_id,
                T0 + second,
                second + 1,  # sequence
                tuple(shown[price] for price in reversed(prices[:10])),
                tuple(shown[price] for price in prices[10:]),
                "XSYN",
                "USD",
            )
        )
    return tuple(books)


BOOKS = feed()
MET = BOOKS[PLACED]


class Buys(BaseStrategy):
    """Buys ``quantity`` once, on ``terms``."""

    def __init__(self, quantity: Decimal, terms: OrderTerms) -> None:
        self._quantity, self._terms = quantity, terms

    def on_depth(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.timestamp != T0 + PLACED:
            return ()
        return (
            Intent(
                STRATEGY,
                ACME.asset_id,
                self._quantity,
                timestamp=event.timestamp,
                terms=self._terms,
            ),
        )


def bought(
    policy: FillPolicy,
    *,
    quantity: Decimal = SIZE,
    terms: OrderTerms = MARKET,
    costs: ExecutionCostModel | None = None,
    plan: ExecutionPlan | None = None,
) -> BacktestResult:
    """The run of one purchase over the feed."""

    config = run_config(
        account="ACC-97",
        currency="USD",
        cash=CASH,
        strategies={STRATEGY: CASH},
        cash_buffer=Decimal(0),
        limits=cash_account_limits(CASH, units=Decimal(50000), zone="UTC"),
        shorting=False,
        whole_units=True,
        commission=FREE_OF_COMMISSION,
        instruments=REGISTRY,
        fill_timing=FillTiming.SAME_EVENT,
        fill_policy=policy,
        seed=97,
        start=T0 - 1.0,
    )
    if costs is not None:
        simulator = ExecutionSimulator(cost_model=costs)
        config = replace(config, pipeline=replace(config.pipeline, simulator=simulator))
    state = start_strategy(
        create_runtime(),
        STRATEGY,
        Buys(quantity, terms),
        config={},
        subscriptions={"depth"},
        at=T0 - 1.0,
    )
    result: BacktestResult = BacktestEngine.run(
        config,
        MarketDataset.of("acme-depth", BOOKS),
        state,
        context_factory(FixedClock(T0), DiscardingLogger()),
        execution=plan,
    )
    return result


def executions(result: BacktestResult) -> list[tuple[float, Decimal, Decimal]]:
    """When, at what price and how much, for each execution of the run."""

    return [
        (report.timestamp, report.fill_price, report.fill_quantity)
        for report in result.state.execution.history
    ]


def by_hand(asks: Sequence[OrderBookLevel], quantity: Decimal) -> list[tuple[Decimal, Decimal]]:
    """What ``quantity`` takes of ``asks``, worked out without the engine."""

    taken: list[tuple[Decimal, Decimal]] = []
    for level in asks:
        if quantity <= 0:
            break
        part = min(level.size, quantity)
        taken.append((level.price, part))
        quantity -= part
    return taken


def middle_of(book: DepthSnapshot) -> Decimal:
    return (book.bids[0].price + book.asks[0].price) / 2


def average(fills: Sequence[tuple[Decimal, Decimal]]) -> Decimal:
    return sum((p * q for p, q in fills), Decimal(0)) / sum((q for _, q in fills), Decimal(0))


def basis_points(paid: Decimal) -> Decimal:
    """What a price costs against the middle of the book the order met."""

    return (paid / middle_of(MET) - 1) * 10000


def agree(what: str, engine: object, hand: object) -> None:
    if engine != hand:
        raise SystemExit(f"{what}: the run says {engine}, and the feed says {hand}.")


def one_order() -> Decimal:
    """The order under four fill models. Returns what the walk cost, in basis points."""

    spread = replace(FREE, spread_model=QuotedHalfSpread())
    impact = replace(spread, impact_model=SquareRootImpact(Decimal("0.0002")))
    answers: list[tuple[str, FillPolicy, ExecutionCostModel | None]] = [
        ("at one price", ImmediateFill(), spread),
        ("capped at the best size", StrictLiquidityCappedFill(), spread),
        ("with an impact model", ImmediateFill(), impact),
        ("walking the book", BookWalkFill(), None),
    ]
    print(f"\n  A market order for {SIZE:,} shares, the book's middle at {middle_of(MET)}")
    print(f"\n  {'filled':<26}{'shares':>8}{'executions':>12}{'average':>12}{'cost, bp':>10}")
    for name, policy, costs in answers:
        fills = [(price, size) for _, price, size in executions(bought(policy, costs=costs))]
        paid = average(fills)
        shares = sum((size for _, size in fills), Decimal(0))
        print(f"  {name:<26}{shares:>8,}{len(fills):>12}{paid:>12.5f}{basis_points(paid):>10.2f}")

    walked = bought(BookWalkFill())
    taken = [(price, size) for _, price, size in executions(walked)]
    agree("The walk", taken, by_hand(MET.asks, SIZE))
    print("\n  The walk, price by price:")
    print(f"  {'price':>10}{'displayed':>12}{'taken':>10}")
    for level, (price, size) in zip(MET.asks, taken, strict=False):
        print(f"  {price:>10}{level.size:>12,}{size:>10,}")
    order = next(iter(walked.state.oms.orders.orders()))
    exact = Decimal("0.0000001")
    agree(
        "The order's average price",
        order.average_fill_price.quantize(exact),
        average(taken).quantize(exact),
    )
    described = execution_assumptions(walked.run.config.pipeline, BookWalkFill())
    recorded = textwrap.fill(f"The run records: {described.venue_conditions[-1]}.", 68)
    print("\n" + textwrap.indent(recorded, "  "))
    return basis_points(average(taken))


def what_a_coefficient_would_have_to_be() -> None:
    """The square-root coefficient that says of each size what the book says."""

    print("\n  The square-root impact coefficient this book implies, by order size:")
    best = MET.asks[0]
    for quantity in (Decimal(n) for n in (2000, 4000, 9000, 12000, 15000)):
        fills = [(p, q) for _, p, q in executions(bought(BookWalkFill(), quantity=quantity))]
        beyond = average(fills) - best.price
        coefficient = beyond / (middle_of(MET) * (quantity / best.size).sqrt())
        print(f"  {quantity:>8,} shares: {beyond:.5f} a share, a coefficient of {coefficient:.6f}")


def in_slices(at_once: Decimal) -> None:
    """The same shares in six slices, each finding what the ones before it left."""

    plan = ExecutionPlan(
        AlgorithmAssignment(TWAP(6, Urgency.neutral()), 30.0, Decimal(100))  # six in half a minute
    )
    result = bought(BookWalkFill(), plan=plan)
    print(f"\n  The same {SIZE:,} shares in six slices over thirty seconds:")
    print(f"  {'second':>8}{'average':>12}{'above the best price':>22}")
    left: dict[Decimal, Decimal] = {}  # what the slices took of each price
    before = PLACED
    done = executions(result)
    for at in sorted({at for at, _, _ in done}):
        second = int(at - T0)
        for book in BOOKS[before + 1 : second + 1]:  # what each later book says was replaced
            shown = {level.price: level.size for level in book.asks}
            left = {
                price: min(size, shown.get(price, Decimal(0)))
                for price, size in left.items()
                if price in shown or price > book.asks[-1].price
            }
        before = second
        book = BOOKS[second]
        offered = [
            OrderBookLevel(level.price, level.size - left.get(level.price, Decimal(0)), 1)
            for level in book.asks
        ]
        slice_fills = [(price, size) for when, price, size in done if when == at]
        hand = by_hand([level for level in offered if level.size > 0], SIZE / 6)
        agree(f"The slice at second {second}", slice_fills, hand)
        for price, size in slice_fills:
            left[price] = left.get(price, Decimal(0)) + size
        paid = average(slice_fills)
        print(f"  {second:>8}{paid:>12.5f}{paid - book.asks[0].price:>22.5f}")
    whole = average([(price, size) for _, price, size in done])
    middles = average([(middle_of(BOOKS[int(at - T0)]), size) for at, _, size in done])
    paid, moved = basis_points(whole), basis_points(middles)
    print(f"  {'in all':>8}{whole:>12.5f}")
    print(f"\n  Against the first middle that is {paid:.2f} bp. The market's own move")
    print(f"  is {moved:.2f} of it: the size cost {paid - moved:.2f}, and {at_once:.2f} at once.")


def with_a_limit() -> None:
    """A limit two cents above the best price takes what is within it, and rests."""

    limit = MET.asks[0].price + 2 * TICK
    result = bought(BookWalkFill(), terms=OrderTerms.limit(limit))
    within = [level for level in MET.asks if level.price <= limit]
    history = result.state.execution.history
    took = [(r.fill_price, r.fill_quantity) for r in history if r.timestamp == T0 + PLACED]
    agree("What the limit order took", took, by_hand(within, SIZE))
    print(f"\n  A limit of {limit}: takes {sum(q for _, q in took):,} shares at once,")
    resting = [r for r in history if r.timestamp > T0 + PLACED]
    if any(r.fill_price != limit or r.liquidity_flag != "MAKER" for r in resting):
        raise SystemExit("What rests at a limit fills there, as a maker.")
    order = next(iter(result.state.oms.orders.orders()))
    print(f"  rests with the remainder, and fills {sum(r.fill_quantity for r in resting):,} more")
    print(
        f"  there by the end: {order.filled_quantity:,} at {order.average_fill_price:.5f} in all."
    )


def main() -> None:
    print("=" * 72)
    print("AlphaLab Example 97 : Buy Through the Displayed Book")
    print("=" * 72)
    at_once = one_order()
    what_a_coefficient_would_have_to_be()
    in_slices(at_once)
    with_a_limit()
    print("\n  Every figure of the walk was worked out again from the feed, and agrees.")


if __name__ == "__main__":
    main()
