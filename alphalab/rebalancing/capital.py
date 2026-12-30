"""What a rebalancing strategy's weights are fractions of (v4.3, ADR-0063 section 6).

A construction answers in weights; a target is a quantity. The capital a
weight is a fraction of is stated, never assumed (AC-12):

* :class:`FixedCapital` -- a constant amount: a mandate's size, or the budget
  the run's allocation gives the strategy;
* :class:`AccountEquity` -- the account's cash in a currency and its positions
  in the strategy's assets, marked at the slice: capital that grows and
  shrinks with the strategy, for a strategy that trades the account alone;
* :class:`AllocatedCapital` -- what the run's budget gives the strategy now, for one
  whose capital another strategy sets during the run (v4.4, ADR-0096).

A researcher's own rule satisfies :class:`CapitalRule`.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol, runtime_checkable

from alphalab.rebalancing.exceptions import RebalancingInputError
from alphalab.strategy.context import StrategyContext

__all__ = ["AccountEquity", "AllocatedCapital", "CapitalRule", "FixedCapital"]


@runtime_checkable
class CapitalRule(Protocol):
    """The amount, in the prices' currency, a rebalancing strategy's weights are fractions of."""

    def rendering(self) -> list[str]:
        """The rule's identity lines."""
        ...

    def amount(
        self,
        context: StrategyContext,
        prices: Mapping[str, Decimal],
        multipliers: Mapping[str, Decimal],
    ) -> Decimal | None:
        """The capital at this slice, or ``None`` when it cannot be stated now.

        ``prices`` and ``multipliers`` cover every asset the strategy priced at
        the slice. ``None`` -- or an amount that is not positive -- means the
        strategy does not rebalance at this slice.
        """
        ...


@dataclass(frozen=True, slots=True)
class FixedCapital:
    """A constant capital: what every weight is a fraction of, at every slice.

    Attributes:
        capital: A positive, finite ``Decimal``, in the currency the strategy's
            assets are priced in.
    """

    capital: Decimal

    def __post_init__(self) -> None:
        if not isinstance(self.capital, Decimal) or not self.capital.is_finite():
            raise RebalancingInputError(f"capital must be a finite Decimal, got {self.capital!r}.")
        if self.capital <= 0:
            raise RebalancingInputError(f"capital is {self.capital}; it must be positive.")

    def rendering(self) -> list[str]:
        return ["capital=fixed", f"amount={self.capital}"]

    def amount(
        self,
        context: StrategyContext,
        prices: Mapping[str, Decimal],
        multipliers: Mapping[str, Decimal],
    ) -> Decimal | None:
        return self.capital


@dataclass(frozen=True, slots=True)
class AccountEquity:
    """The account's cash in ``currency`` plus its positions in the strategy's assets, marked.

    ``cash(currency) + sum_a quantity_a * price_a * multiplier_a`` over the
    assets priced at the slice: what the strategy is worth when it trades the
    account alone and every asset is priced in ``currency``, which the
    researcher states. Positions in other assets are not counted, and nothing
    is converted: a book in two currencies needs a rule of its own.

    A position whose gains settle as cash -- a future, a perpetual -- adds nothing
    beyond them, and its cash holds them already: every mark has paid it. Until v4.5
    its notional was counted, so a book of futures read itself as worth several times
    the account and sized each rebalance on that (V45-F35).

    Attributes:
        currency: The currency the cash is read in and the assets are priced in.
    """

    currency: str

    def __post_init__(self) -> None:
        if not isinstance(self.currency, str) or not self.currency.strip():
            raise RebalancingInputError(f"currency must be named, got {self.currency!r}.")

    def rendering(self) -> list[str]:
        return ["capital=account_equity", f"currency={self.currency!r}"]

    def amount(
        self,
        context: StrategyContext,
        prices: Mapping[str, Decimal],
        multipliers: Mapping[str, Decimal],
    ) -> Decimal | None:
        total = context.portfolio.cash(self.currency)
        for asset in sorted(prices):
            quantity = context.portfolio.quantity(asset)
            if quantity and not _settles_as_cash(context, asset):
                total += quantity * prices[asset] * multipliers[asset]
        return total if total > 0 else None


def _settles_as_cash(context: StrategyContext, asset: str) -> bool:
    """Whether what ``asset`` gains is paid in cash at every mark, as its record says."""

    record = context.universe.instrument(asset)
    economics = getattr(record, "economics", None)
    return economics is not None and not economics.settlement.pays_notional


@dataclass(frozen=True, slots=True)
class AllocatedCapital:
    """What the run's budget gives the strategy now (v4.4, ADR-0096).

    ``context.capital.amount``: the strategy's amount in
    ``CapitalBudget.strategy_budgets``, as the run's allocator last set it, in the
    budget's currency -- which the strategy's assets are priced in, or converted
    into. The same strategy then runs alone on a stated amount or in a book whose
    capital is moved between its strategies.

    Zero is an answer here, not the absence of one: the allocator gives the
    strategy nothing, and it closes what it holds. It builds its book again when
    it is given capital and a trigger fires. A context that states no capital
    (:class:`~alphalab.strategy.NoCapital`) is one it does not rebalance in.
    """

    def rendering(self) -> list[str]:
        return ["capital=allocated"]

    def amount(
        self,
        context: StrategyContext,
        prices: Mapping[str, Decimal],
        multipliers: Mapping[str, Decimal],
    ) -> Decimal | None:
        return context.capital.amount if context.capital.available else None
