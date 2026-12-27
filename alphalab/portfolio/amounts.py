"""Money accumulated per currency, and the one place it is summed into one.

``PortfolioState.realized_pnl`` and ``PortfolioState.commission_paid`` were
single cumulative ``Decimal`` scalars naming no currency. ADR-0033 decision 13
named that as the first two of four blockers standing between AlphaLab and
settlement-level multi-currency, in its own words:

    ``PortfolioState.realized_pnl`` and ``commission_paid`` are single cumulative
    scalars that name no currency, and a run trading in two would sum them
    across both.

That is what this type removes. A :class:`CurrencyAmounts` is a mapping from
currency to an exact amount, so a fill booked in JPY accrues against JPY and a
fill booked in USD against USD, and no addition is ever performed across two.

Why this is not :class:`~alphalab.portfolio.cash.CashLedger`
------------------------------------------------------------

They look alike -- both are ``currency -> Decimal`` -- and they are different
values with different invariants, which is why merging them would be a category
error rather than a simplification:

============================ ====================================================
``CashLedger``               Settled money. Has *reservations*, refuses an
                             overdraft through
                             :class:`~alphalab.portfolio.exceptions.InsufficientFundsError`,
                             and answers "what can I spend?".
``CurrencyAmounts``          An accounting *result*. Has no reservations, refuses
                             nothing, and is freely negative -- realized P&L is
                             negative on a losing trade and that is not an error.
============================ ====================================================

Reporting, and where the conversion happens
--------------------------------------------

This type is **settlement truth**: what was actually realized, in the currency it
was actually realized in. It is deliberately not a reporting figure.
:meth:`total_in` is the one place a per-currency accumulation becomes a single
number, it takes an explicit :class:`~alphalab.portfolio.fx.FxRates`, and it
returns the conversions it performed alongside the total -- so a converted figure
stays attributable, which is the property ADR-0020 removed a number for lacking.

That split is the whole of the task ADR-0033 left open: **trade and settlement
currency stay separate from reporting and valuation currency**, and the rate that
joins them is stated rather than assumed.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import suppress
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.currency_units import CurrencyUnits
from alphalab.common.evolve import slot_init
from alphalab.portfolio.exceptions import MixedCurrencyValuationError, PortfolioError
from alphalab.portfolio.fx import NO_RATES, FxConversion, FxRates
from alphalab.portfolio.money import ZERO_MONEY

__all__ = ["CurrencyAmounts"]


@slot_init
@dataclass(frozen=True, slots=True)
class CurrencyAmounts(Mapping[str, Decimal]):
    """An immutable per-currency accumulation of exact monetary amounts.

    A ``Mapping``, so every existing read -- ``amounts["USD"]``, ``len``,
    iteration, ``dict(amounts)`` -- works without a helper. Every mutation
    returns a new value, like every other state in AlphaLab.

    Attributes:
        amounts: Currency -> total. Only currencies that have actually accrued
            appear; a currency that has never been booked is absent rather than
            zero, and :meth:`of` returns ``0.00`` for it. That distinction is
            the same one :func:`~alphalab.portfolio.valuation.foreign_currencies`
            draws for a spent cash balance.
    """

    amounts: Mapping[str, Decimal] = field(default_factory=dict)

    # -- Mapping ----------------------------------------------------------- #

    def __getitem__(self, currency: str) -> Decimal:
        return self.amounts[currency]

    def __iter__(self) -> Iterator[str]:
        return iter(self.amounts)

    def __len__(self) -> int:
        return len(self.amounts)

    # -- Value operations --------------------------------------------------- #

    @classmethod
    def single(cls, amount: Decimal, currency: str) -> CurrencyAmounts:
        """One currency, one amount. The usual way to build a non-empty value."""

        return cls({currency: amount})

    def of(self, currency: str) -> Decimal:
        """The total accrued in ``currency``, or ``0.00`` if none has."""

        return self.amounts.get(currency, ZERO_MONEY)

    def add(self, amount: Decimal, currency: str) -> CurrencyAmounts:
        """A new value with ``amount`` added to ``currency``, exactly.

        Nothing is rounded here. :mod:`alphalab.portfolio.money` rule 2 puts the
        one rounding at whoever produces an amount: every fill path rounds a
        fill's notional and commission at entry, a position rounds its market
        value, and an exposure built from contract notionals stays exact. Until
        v3.10 this rounded again, to one cent whatever the currency.
        """

        if not currency.strip():
            raise PortfolioError(
                "An amount must name the currency it is in. A currency-less "
                "accumulation is exactly what ADR-0033 decision 13 named as the "
                "blocker to settlement-level multi-currency."
            )
        total = ACCOUNTING_CONTEXT.add(self.of(currency), amount)
        return CurrencyAmounts({**self.amounts, currency: total})

    @property
    def currencies(self) -> tuple[str, ...]:
        """Every currency this value has accrued in, sorted."""

        return tuple(sorted(self.amounts))

    @property
    def is_single_currency(self) -> bool:
        """Whether at most one currency has accrued.

        ``True`` for an empty value: a book that has realized nothing is not a
        mixed book, and treating it as one would make every fresh portfolio
        need a rate.
        """

        return len(self.amounts) <= 1

    def total_in(
        self,
        currency: str,
        rates: FxRates = NO_RATES,
        as_of: float | None = None,
        *,
        units: CurrencyUnits | None = None,
    ) -> tuple[Decimal, tuple[FxConversion, ...]]:
        """Express the whole accumulation in ``currency``, and say how.

        The **one** place a per-currency accumulation becomes a single figure.
        Returns the total *and* every conversion performed, so a caller that
        reports the number can also report the rates behind it.

        A zero amount in another currency is skipped: it converts to zero, and
        recording a rate for it would put noise in the provenance -- the same
        rule :func:`~alphalab.portfolio.valuation.cash_in` follows.

        Raises:
            MixedCurrencyValuationError: If another currency has accrued and no
                rates at all were supplied. The message says which currencies,
                because "cannot value" is not actionable and "no rate for JPY"
                is.
            MissingRateError: If rates were supplied and this pair is not among
                them.
            StaleRateError: If the only rate for a pair is older than the table
                tolerates at ``as_of``.
        """

        amounts = self.amounts
        if len(amounts) == 1 and currency in amounts:
            # The one currency there is, and the one asked for: added to nothing,
            # as below, and nothing converted (v4.4, FUT-054).
            return ZERO_MONEY + amounts[currency], ()
        total = ZERO_MONEY
        performed: list[FxConversion] = []
        for held, amount in amounts.items():
            if held == currency:
                total += amount
                continue
            if amount == ZERO_MONEY:
                continue
            if not rates:
                raise MixedCurrencyValuationError(
                    f"This accumulation holds {list(self.currencies)} and cannot be "
                    f"expressed as one figure in {currency!r}: no FX rates were "
                    "supplied, so there is no honest single number to return. Pass an "
                    "alphalab.portfolio.fx.FxRates table covering "
                    f"{[c for c in self.currencies if c != currency]}, or read each "
                    "currency separately with of()."
                )
            conversion = rates.convert(amount, held, currency, as_of, units=units)
            total += conversion.converted
            performed.append(conversion)
        return total, tuple(performed)

    def __repr__(self) -> str:
        rendered = ", ".join(f"{c}={self.amounts[c]}" for c in self.currencies)
        return f"CurrencyAmounts({rendered})"

    def __serializable__(self) -> dict[str, Decimal]:
        """Serialize as the mapping it stands for, in sorted-key order."""

        return {currency: self.amounts[currency] for currency in self.currencies}

    @classmethod
    def __from_serializable__(cls, written: Any) -> CurrencyAmounts:
        """What :meth:`__serializable__` wrote, each amount from its text (v4.4, V44-F76).

        Raises:
            PortfolioError: If ``written`` is not a mapping of amounts written as text.
        """

        if not isinstance(written, Mapping):
            raise PortfolioError(f"{written!r} is not a mapping of currencies to amounts.")
        return cls({currency: _amount(currency, text) for currency, text in written.items()})


def _amount(currency: str, text: Any) -> Decimal:
    if isinstance(text, str):
        with suppress(InvalidOperation):
            return Decimal(text)
    raise PortfolioError(f"{text!r} is not an amount of {currency}, written as text.")
