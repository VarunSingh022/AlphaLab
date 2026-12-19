"""A rebalancing strategy's currency, and how each other currency converts into it (v4.3, ADR-0077).

A rebalancing strategy weighs its book as positions' values over its capital,
and sizes its targets the same way. With every asset priced in one currency
that needs no rate. With a universe across markets it needs one for each other
currency, and a strategy's context holds no rate table: what it sees is an FX
record's price, a spot pair quoted like any instrument (ADR-0067).

:class:`CurrencyConversion` states the strategy's currency and, for each other
currency its assets are priced in, the spot pair whose price converts that
currency into it. The pair's declared terms say which way it is quoted, so
nothing is read from a symbol. Nothing else converts: no rate is triangulated
through a third currency, inverted from a pair not named, or held over from
an earlier slice.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from types import MappingProxyType

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import FxKind, FxTerms
from alphalab.rebalancing.exceptions import RebalancingInputError
from alphalab.strategy.context import StrategyContext

__all__ = ["CurrencyConversion"]

_ONE = Decimal("1")


def _currency(value: object, what: str) -> str:
    if not isinstance(value, str) or len(value) != 3 or not value.isalpha() or not value.isupper():
        raise RebalancingInputError(f"{what} is an ISO 4217 code such as 'USD', got {value!r}.")
    return value


@dataclass(frozen=True, slots=True)
class CurrencyConversion:
    """The strategy's currency, and the spot pair each other currency converts by.

    Attributes:
        currency: What the strategy's capital, weights and targets are in.
        rates: Each other currency its assets are priced in -> the asset id of
            the spot FX record of that currency and :attr:`currency`, whose
            price at a slice converts it.

    Raises:
        RebalancingInputError: If a currency is not an ISO 4217 code, the
            strategy's own currency is given a rate, or a record is not named.
    """

    currency: str
    rates: Mapping[str, str]

    def __post_init__(self) -> None:
        _currency(self.currency, "A strategy's currency")
        if not isinstance(self.rates, Mapping):
            raise RebalancingInputError(f"rates is a mapping, got {self.rates!r}.")
        for currency, asset in self.rates.items():
            _currency(currency, "A converted currency")
            if currency == self.currency:
                raise RebalancingInputError(
                    f"{currency} is the strategy's own currency, which needs no rate."
                )
            if not isinstance(asset, str) or not asset.strip():
                raise RebalancingInputError(
                    f"{currency} converts by a named FX record's price, got {asset!r}."
                )
        object.__setattr__(self, "rates", MappingProxyType(dict(sorted(self.rates.items()))))

    def rendering(self) -> list[str]:
        """The conversion's identity lines."""

        return [f"currency={self.currency}", *(f"rate.{c}={a}" for c, a in self.rates.items())]

    def rate(self, context: StrategyContext, currency: str) -> Decimal | None:
        """One unit of ``currency`` in :attr:`currency` at the slice, or ``None`` when unpriced.

        Read from the stated record's price: as quoted, for a pair quoted in the
        strategy's currency; its reciprocal for one quoted the other way.

        Raises:
            RebalancingInputError: If the conversion states no record for
                ``currency``, or the record is not in the run's registry, or
                is not a spot pair of ``currency`` and the strategy's currency.
        """

        if currency == self.currency:
            return _ONE
        asset = self.rates.get(currency)
        if asset is None:
            raise RebalancingInputError(
                f"An asset is priced in {currency}, and the strategy's conversion into "
                f"{self.currency} states no rate for it (ADR-0077): nothing is converted that "
                "the strategy does not name."
            )
        record = context.universe.instrument(asset)
        terms = record.terms if isinstance(record, InstrumentRecord) else None
        if (
            not isinstance(terms, FxTerms)
            or terms.kind is not FxKind.SPOT
            or {terms.base, terms.quote} != {currency, self.currency}
        ):
            raise RebalancingInputError(
                f"{currency} converts by {asset!r}, which is not a spot pair of {currency} and "
                f"{self.currency} in the run's registry: a price is converted at spot, by a "
                "pair whose declared terms say which way it is quoted."
            )
        price = context.market.price(asset)
        if price is None or not price.is_finite() or price <= 0:
            return None
        if terms.base == currency:
            return price
        return ACCOUNTING_CONTEXT.divide(_ONE, price)
